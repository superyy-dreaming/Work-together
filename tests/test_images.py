import base64
import hashlib
import http.client
import struct
import zlib

from tests.support import HTTPCase


def png(width=64, height=64, color=b"\x22\x66\xaa"):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress((b"\0" + color * width) * height)) + chunk(b"IEND", b""))


class ImageTests(HTTPCase):
    def setUp(self):
        super().setUp()
        self.worker = self.node()

    def image_task(self, **changes):
        data = {"title": "合成生图协议测试", "task_type": "image", "assignee": self.worker["account"],
                "generation_authorized": True, "criteria": "方形、纯色协议样本，非模型生成证明",
                "image": {"prompt": "蓝色方形协议样本", "count": 1, "aspect_ratio": "1:1"}}
        data.update(changes)
        return self.request("POST", "/api/tasks", data, self.admin)

    def start_image(self, **changes):
        status, task = self.image_task(**changes)
        self.assertEqual(status, 200, task)
        status, execution = self.request("POST", "/api/tasks/claim", {
            "dispatch_id": task["dispatch_id"], "image_protocol": 1}, self.worker["exec_token"])
        self.assertEqual(status, 200, execution)
        return task, execution

    def upload(self, task, execution, raw=None, **changes):
        data = {"dispatch_id": task["dispatch_id"], "attempt_id": execution["attempt_id"],
                "epoch": execution["epoch"], "slot": 1, "alt": "合成蓝色方形",
                "png_base64": base64.b64encode(raw if raw is not None else png()).decode()}
        data.update(changes)
        return self.request("POST", "/api/tasks/images", data, self.worker["exec_token"])

    def complete(self, task, execution):
        return self.finish(task, self.worker["exec_token"], attempt_id=execution["attempt_id"], epoch=execution["epoch"])

    def binary(self, image_id, token=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        try:
            conn.request("GET", "/api/images/" + image_id,
                         headers={"Authorization": "Bearer " + token} if token else {})
            response = conn.getresponse()
            return response.status, response.getheader("Content-Type"), response.read()
        finally:
            conn.close()

    def test_complete_manual_image_workflow_and_backup(self):
        task, execution = self.start_image()
        status, saved = self.upload(task, execution)
        self.assertEqual(status, 200, saved)
        self.assertEqual(self.complete(task, execution)[0], 200)
        self.assertEqual(self.complete(task, execution)[0], 200)
        self.app.service.review.tick()
        status, detail = self.request("GET", "/api/tasks/" + task["id"], token=self.admin)
        self.assertEqual(detail["task"]["task_type"], "image")
        self.assertEqual(detail["review"]["job"]["state"], "awaiting_human")
        self.assertFalse(detail["review"]["job"]["checks"]["complete"])
        self.assertEqual(self.binary(saved["id"], self.admin), (200, "image/png", png()))
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"]}, self.admin)[0], 400)
        self.assertEqual(self.request("POST", "/api/tasks/accept", {"id": task["id"], "reviewed_images": [saved["id"]]}, self.admin)[0], 200)
        self.assertEqual(self.complete(task, execution)[0], 200)
        # 图片随 SQLite 快照恢复，避免代码包回滚或数据库备份丢失文件。
        from pathlib import Path
        from scripts.sqlite_backup import snapshot, restore_check
        folder = Path(self.temporary.name)
        snapshot(folder / "test.db", folder / "snapshot.db")
        self.assertTrue(restore_check(folder / "snapshot.db", folder / "restored.db")["verified"])

    def test_old_poll_and_claim_cannot_take_image(self):
        _, task = self.image_task()
        self.assertFalse(self.request("GET", self.worker["poll_url"])[1]["has_task"])
        poll = self.request("GET", self.worker["poll_url"] + "?image_protocol=1")[1]
        self.assertTrue(poll["has_task"])
        self.assertEqual(poll["image"]["count"], 1)
        self.assertEqual(self.claim(task, self.worker["exec_token"])[1]["code"], "image_protocol_required")
        # 老协议仍可跨过生图任务找到后面的文本任务。
        text = self.task()
        self.assertEqual(self.request("GET", self.worker["poll_url"])[1]["dispatch_id"], text["dispatch_id"])

    def test_requires_assignee_authorization_and_manual_policy(self):
        for changes in ({"assignee": None}, {"generation_authorized": False}, {"review_policy": "rules"},
                        {"review_policy": "assisted"}, {"task_type": "video"},
                        {"image": {"prompt": "x", "count": 1, "aspect_ratio": []}}):
            with self.subTest(changes=changes):
                self.assertEqual(self.image_task(**changes)[0], 400)
        self.assertEqual(self.image_task(assignee="absent@example.invalid")[0], 404)

    def test_credentials_rotation_invalidates_queued_image_authorization(self):
        _, task = self.image_task()
        _, rotated = self.request("POST", "/api/nodes/rotate", {
            "account": self.worker["account"], "credential_version": 1, "confirm": True}, self.admin)
        self.assertFalse(self.request("GET", rotated["poll_url"] + "?image_protocol=1")[1]["has_task"])
        status, error = self.request("POST", "/api/tasks/claim", {
            "dispatch_id": task["dispatch_id"], "image_protocol": 1}, rotated["exec_token"])
        self.assertEqual((status, error["code"]), (409, "image_authorization_stale"))

    def test_images_cannot_complete_without_exact_count_and_attempt(self):
        task, execution = self.start_image(image={"prompt": "蓝色方形", "count": 2, "aspect_ratio": "1:1"})
        self.assertEqual(self.complete(task, execution)[1]["code"], "images_incomplete")
        self.assertEqual(self.upload(task, execution)[0], 200)
        self.assertEqual(self.complete(task, execution)[0], 409)
        self.assertEqual(self.upload(task, execution, slot=2)[0], 200)
        self.assertEqual(self.finish(task, self.worker["exec_token"])[1]["code"], "stale_execution")
        self.assertEqual(self.complete(task, execution)[0], 200)

    def test_upload_is_immutable_and_idempotent(self):
        task, execution = self.start_image()
        status, first = self.upload(task, execution)
        self.assertEqual(status, 200)
        self.assertEqual(self.upload(task, execution), (200, first))
        self.assertEqual(self.upload(task, execution, raw=png(color=b"\xff\0\0"))[1]["code"], "image_conflict")
        self.assertEqual(self.upload(task, execution, alt="different")[0], 409)
        self.assertEqual(self.upload(task, execution, epoch=2)[0], 409)
        self.assertEqual(self.complete(task, execution)[0], 200)
        self.assertEqual(self.upload(task, execution), (200, first))

    def test_png_validation_and_ratio(self):
        task, execution = self.start_image()
        for raw in (b"<svg/>", png()[:-2], png() + b"x", png(4097, 64),
                    png().replace(b"IDAT", b"JUNK"), b"x" * (4 * 1024 * 1024 + 1)):
            with self.subTest(size=len(raw)):
                self.assertEqual(self.upload(task, execution, raw=raw)[0], 400)
        self.assertEqual(self.upload(task, execution, raw=png(128, 64))[1]["code"], "image_ratio_mismatch")
        self.assertEqual(self.upload(task, execution, slot=0)[0], 400)
        self.assertEqual(self.upload(task, execution, png_base64="https://invalid/image.png")[0], 400)

    def test_foreign_upload_and_private_download(self):
        task, execution = self.start_image()
        other = self.node("other@example.invalid")
        current = self.worker
        self.worker = other
        self.assertEqual(self.upload(task, execution)[0], 403)
        self.worker = current
        _, saved = self.upload(task, execution)
        self.assertEqual(self.binary(saved["id"])[0], 401)
        self.assertEqual(self.binary(saved["id"], other["exec_token"])[0], 401)
        _, pub = self.request("POST", "/api/publishers", {
            "account": "publisher@example.invalid", "reviewer": "reviewer@example.invalid"}, self.admin)
        self.assertEqual(self.binary(saved["id"], pub["publisher_token"])[0], 404)

    def test_text_result_compatibility_and_unknown_upload(self):
        task = self.task()
        _, execution = self.claim(task, self.worker["exec_token"])
        self.assertEqual(self.upload(task, execution)[0], 400)
        self.assertEqual(self.finish(task, self.worker["exec_token"])[0], 200)
        self.assertEqual(self.task_state(task)["task_type"], "text")

    def test_concurrent_same_upload_saves_one_artifact(self):
        from concurrent.futures import ThreadPoolExecutor
        task, execution = self.start_image()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self.upload(task, execution), range(2)))
        self.assertEqual(results[0][0], 200)
        self.assertEqual(results[0], results[1])
        detail = self.request("GET", "/api/tasks/" + task["id"], token=self.admin)[1]
        self.assertEqual(len(detail["artifacts"]), 1)

    def test_publisher_can_read_own_image_and_receives_notice(self):
        _, owner = self.request("POST", "/api/publishers", {
            "account": "owner@example.invalid", "reviewer": "reviewer@example.invalid"}, self.admin)
        status, task = self.request("POST", "/api/tasks", {
            "title": "发布者生图测试", "task_type": "image", "assignee": self.worker["account"],
            "generation_authorized": True, "criteria": "方形测试", "image": {
                "prompt": "蓝色", "count": 1, "aspect_ratio": "1:1"}}, owner["publisher_token"])
        self.assertEqual(status, 200)
        _, execution = self.request("POST", "/api/tasks/claim", {
            "dispatch_id": task["dispatch_id"], "image_protocol": 1}, self.worker["exec_token"])
        _, image = self.upload(task, execution)
        self.assertEqual(self.complete(task, execution)[0], 200)
        self.assertEqual(self.binary(image["id"], owner["publisher_token"])[0], 200)
        self.assertEqual(self.binary(image["id"], owner["review_token"])[0], 401)
        self.app.service.review.tick()
        self.assertTrue(self.request("GET", owner["inbox_poll_url"])[1]["has_event"])

    def test_oversized_decompressed_png_is_rejected(self):
        task, execution = self.start_image()
        raw = png()
        def chunk(kind, value):
            return struct.pack(">I", len(value)) + kind + value + struct.pack(">I", zlib.crc32(kind + value) & 0xffffffff)
        broken = raw[:33] + chunk(b"IDAT", zlib.compress(b"\0" * (64 * 64 * 3 * 20))) + chunk(b"IEND", b"")
        self.assertEqual(self.upload(task, execution, raw=broken)[1]["code"], "invalid_png")
