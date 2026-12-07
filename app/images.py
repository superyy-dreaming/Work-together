"""生图 v1：限定任务授权、PNG 产物与执行代次绑定，不执行生成服务或抓取外链。"""
import base64
import binascii
import hashlib
import json
import re
import secrets
import struct
import time
import zlib

from app.domain import ApiError, text

MAX_BYTES = 4 * 1024 * 1024
RATIOS = {"1:1": 1, "4:3": 4 / 3, "3:4": 3 / 4, "16:9": 16 / 9, "9:16": 9 / 16}


def spec(data):
    kind = data.get("task_type", "text")
    if kind not in ("text", "image"):
        raise ApiError(400, "invalid_task_type", "任务类型须为 text 或 image")
    if kind == "text":
        if "image" in data:
            raise ApiError(400, "invalid_task_type", "图片要求只能用于生图任务")
        return None
    value = data.get("image")
    if not isinstance(value, dict):
        raise ApiError(400, "invalid_image_spec", "请填写生图要求")
    prompt = text(value, "prompt", 10000)
    negative = text(value, "negative_prompt", 2000, optional=True)
    count, ratio = value.get("count"), value.get("aspect_ratio")
    if type(count) is not int or not 1 <= count <= 4 or not isinstance(ratio, str) or ratio not in RATIOS:
        raise ApiError(400, "invalid_image_spec", "请选择 1–4 张图片及支持的画面比例")
    if re.search(r"(?:https?://|www\.)", prompt + negative, re.I):
        raise ApiError(400, "external_link", "首版生图只接收文字提示，不支持参考图或外链")
    if data.get("review_policy", "manual") != "manual":
        raise ApiError(400, "image_manual_review", "生图任务需要人工核对画面，不支持规则或 AI 自动验收")
    text(data, "criteria", 10000)
    if data.get("generation_authorized") is not True:
        raise ApiError(400, "image_authorization_required", "请先确认指定账号负责人已授权本次生图")
    if not data.get("assignee"):
        raise ApiError(400, "image_assignee_required", "生图必须指定已确认授权的执行账号")
    return {"prompt": prompt, "negative_prompt": negative, "count": count,
            "aspect_ratio": ratio, "format": "png", "protocol": 1}


def instructions(value):
    return (f"生图任务：{value['count']} 张，比例 {value['aspect_ratio']}，PNG。\n"
            f"画面要求：{value['prompt']}\n避免出现：{value['negative_prompt'] or '无补充'}\n"
            "仅使用该账号已获授权的生图能力；如需额外批准或付款请停止并联系负责人。"
            "产物上传本平台；不接受仅返回外链、文件路径或文字描述代替图片。")


def validate_png(raw):
    """核对 CRC、结构、尺寸、完整解压长度及扫描行过滤器；仅 RGB/RGBA8 非交错 PNG。"""
    def invalid(message="图片损坏或不符合 PNG v1 要求"):
        raise ApiError(400, "invalid_png", message)
    if not 57 <= len(raw) <= MAX_BYTES or raw[:8] != b"\x89PNG\r\n\x1a\n":
        invalid("仅支持不超过 4 MiB 的 PNG 图片")
    offset, count, header, ended, idat_ended = 8, 0, None, False, False
    compressed = bytearray()
    colors = {}
    while offset < len(raw):
        if offset + 12 > len(raw):
            invalid()
        size = struct.unpack(">I", raw[offset:offset + 4])[0]
        end = offset + size + 12
        if end > len(raw):
            invalid()
        kind, payload = raw[offset + 4:offset + 8], raw[offset + 8:end - 4]
        if (binascii.crc32(kind + payload) & 0xffffffff) != struct.unpack(">I", raw[end - 4:end])[0]:
            invalid()
        count += 1
        if count > 4096 or count == 1 and kind != b"IHDR":
            invalid()
        if kind == b"IHDR":
            if header or size != 13:
                invalid()
            width, height, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", payload)
            if not (64 <= width <= 4096 and 64 <= height <= 4096):
                invalid("图片每边须为 64–4096 像素")
            if depth != 8 or color not in (2, 6) or compression or filtering or interlace:
                invalid("请转换为 8 位 RGB/RGBA、非交错 PNG 后回传")
            header = payload
        elif kind == b"IDAT":
            if idat_ended:
                invalid()
            compressed.extend(payload)
        elif kind == b"IEND":
            if size or not compressed or end != len(raw):
                invalid()
            ended = True
        else:
            if compressed:
                idat_ended = True
            if kind in (b"acTL", b"fcTL", b"fdAT") or not kind[0] & 32 and kind != b"PLTE":
                invalid("不支持动画或未知的 PNG 关键区块")
            if kind in (b"iCCP", b"tRNS"):
                invalid("请转换为 sRGB RGB/RGBA PNG，不使用 ICC 或独立透明区块")
            if kind in (b"sRGB", b"gAMA", b"cHRM"):
                if kind in colors or compressed or len(payload) != {b"sRGB": 1, b"gAMA": 4, b"cHRM": 32}[kind]:
                    invalid()
                if kind == b"sRGB" and payload[0] > 3 or kind == b"gAMA" and int.from_bytes(payload, "big") == 0:
                    invalid()
                colors[kind] = payload
        offset = end
    if not header or not ended:
        invalid()
    stride = width * (4 if color == 6 else 3) + 1
    expected, total = stride * height, 0
    decoder, pending = zlib.decompressobj(), bytes(compressed)
    try:
        while pending:
            block = decoder.decompress(pending, min(65536, expected - total + 1))
            for index in range((-total) % stride, len(block), stride):
                if block[index] > 4:
                    invalid()
            total += len(block)
            if total > expected:
                invalid()
            pending = decoder.unconsumed_tail
        if total != expected or not decoder.eof or decoder.unused_data:
            invalid()
    except zlib.error as error:
        raise ApiError(400, "invalid_png", "PNG 压缩数据无效") from error
    # 仅保存绘图必要区块，剥离文件内文本、时间、EXIF 等元数据。
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", binascii.crc32(kind + value) & 0xffffffff)
    clean = (raw[:8] + chunk(b"IHDR", header) + b"".join(chunk(k, v) for k, v in sorted(colors.items()))
             + chunk(b"IDAT", bytes(compressed)) + chunk(b"IEND", b""))
    return clean, width, height


class Images:
    def __init__(self, service):
        self.s = service

    @staticmethod
    def get(c, task_id):
        row = c.execute("SELECT * FROM image_tasks WHERE task_id=?", (task_id,)).fetchone()
        if not row:
            return None
        current = c.execute("""SELECT s.credential_version FROM tasks t
            JOIN node_settings s ON s.account=t.assignee WHERE t.id=?""", (task_id,)).fetchone()
        return {**json.loads(row["spec"]), "authorized_by": row["authorized_by"],
                "credential_version": row["credential_version"], "authorization": "manual_per_task",
                "authorization_current": bool(current and current[0] == row["credential_version"])}

    def create(self, c, task_id, value, assignee, actor):
        node = self.s.credential_row(c, assignee)
        c.execute("INSERT INTO image_tasks VALUES(?,?,?,?,?)",
                  (task_id, json.dumps(value, ensure_ascii=False), actor or "admin",
                   node["credential_version"], time.time()))
        self.s.event(c, "image_authorized", actor or "admin", task_id=task_id, account=assignee)

    def guard(self, c, task_id, identity, data):
        value = self.get(c, task_id)
        if not value:
            return {}
        if identity.legacy or data.get("image_protocol") != 1:
            raise ApiError(409, "image_protocol_required", "生图需实名节点适配 image_protocol:1")
        node = self.s.credential_row(c, identity.account)
        if node["credential_version"] != value["credential_version"]:
            raise ApiError(409, "image_authorization_stale", "凭据已轮换，本次生图授权需重新核对；请重新发布")
        return {"task_type": "image", "image": value}

    @staticmethod
    def artifacts(c, task_id):
        return [dict(row) for row in c.execute(
            """SELECT id,slot,width,height,size,sha256,alt,attempt_id FROM image_artifacts
               WHERE task_id=? ORDER BY slot""", (task_id,))]

    @staticmethod
    def binding(execution, data):
        if data.get("attempt_id") != execution["attempt_id"] or data.get("epoch") != execution["epoch"]:
            raise ApiError(409, "stale_execution", "图片操作必须绑定当前 attempt_id 与 epoch")

    def upload(self, token, data):
        dispatch = text(data, "dispatch_id", 128)
        alt = text(data, "alt", 500)
        encoded = text(data, "png_base64", 6 * 1024 * 1024)
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as error:
            raise ApiError(400, "invalid_png", "请提供纯 PNG base64，不含 data: 前缀") from error
        raw, width, height = validate_png(raw)
        sha = hashlib.sha256(raw).hexdigest()
        with self.s.session(write=True) as c:
            identity = self.s.identity(c, token)
            execution = c.execute("SELECT * FROM executions WHERE dispatch_id=?", (dispatch,)).fetchone()
            if not execution or execution["executor"] != identity.account:
                raise ApiError(403, "wrong_executor", "只有当前领取者可以上传图片")
            self.binding(execution, data)
            value = self.get(c, execution["task_id"])
            slot = data.get("slot")
            if not value or type(slot) is not int or not 1 <= slot <= value["count"]:
                raise ApiError(400, "invalid_image_slot", "图片序号超出该任务要求")
            if abs(width / height / RATIOS[value["aspect_ratio"]] - 1) > 0.02:
                raise ApiError(400, "image_ratio_mismatch", "图片比例不符合要求，允许像素取整的 2% 误差")
            existing = c.execute("SELECT * FROM image_artifacts WHERE task_id=? AND slot=?",
                                 (execution["task_id"], slot)).fetchone()
            if existing:
                if existing["sha256"] != sha or existing["alt"] != alt:
                    raise ApiError(409, "image_conflict", "该序号已保存不同图片或说明，拒绝覆盖")
                return {"id": existing["id"], "sha256": sha, "slot": slot}
            if execution["state"] != "running":
                raise ApiError(409, "state_conflict", "完成后不能新增图片")
            image_id = secrets.token_hex(16)
            c.execute("INSERT INTO image_artifacts VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                      (image_id, execution["task_id"], execution["attempt_id"], slot,
                       width, height, len(raw), sha, alt, raw, time.time(), "image/png"))
            self.s.event(c, "image_uploaded", identity.account, task_id=execution["task_id"])
            return {"id": image_id, "sha256": sha, "slot": slot}

    def finish_digest(self, c, execution, data, result):
        value = self.get(c, execution["task_id"])
        if not value:
            return hashlib.sha256(result.encode()).hexdigest()
        self.binding(execution, data)
        artifacts = self.artifacts(c, execution["task_id"])
        if len(artifacts) != value["count"] or any(a["attempt_id"] != execution["attempt_id"] for a in artifacts):
            raise ApiError(409, "images_incomplete", "图片尚未传齐，请完成上传后再提交验收")
        manifest = {"result": result, "images": artifacts}
        return hashlib.sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def read(self, token, image_id):
        with self.s.session() as c:
            row = c.execute("SELECT task_id FROM image_artifacts WHERE id=?", (image_id,)).fetchone()
            if not row:
                raise ApiError(404, "unknown_image", "图片不存在")
            self.s.review.can_read(c, token, row["task_id"])
            return c.execute("SELECT data FROM image_artifacts WHERE id=?", (image_id,)).fetchone()[0]
