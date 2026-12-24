
import json
import os
import unittest
import importlib.util
from pathlib import Path
from unittest.mock import Mock, patch


# 1. Tạo S3 mock và biến môi trường giả
mock_s3 = Mock()

env = {
    "BUCKET_NAME": "test-bucket",
    "ALLOWED_ORIGIN": "http://localhost:3000"
}

# 2. Import Lambda mà không tạo kết nối AWS thật
lambda_path = (
    Path(__file__).resolve().parent.parent
    / "lambda"
    / "upload_url"
    / "lambda_function.py"
)

with patch.dict(os.environ, env):
    with patch("boto3.client", return_value=mock_s3):
        spec = importlib.util.spec_from_file_location(
            "upload_url_lambda",
            lambda_path
        )
        upload_url_lambda = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upload_url_lambda)


class TestUploadURL(unittest.TestCase):

    def setUp(self):
        mock_s3.reset_mock()

        # Xóa lỗi giả từ test trước
        mock_s3.generate_presigned_url.side_effect = None

        # Thiết lập kết quả mặc định
        mock_s3.generate_presigned_url.return_value = (
            "https://test-bucket.s3.amazonaws.com/test-presigned-url"
        )

    # Hàm tạo event giả
    def make_event(self, body):
        return {
            "body": json.dumps(body)
        }

    # Hàm gọi Lambda và đọc response
    def call_lambda(self, body):
        event = self.make_event(body)
        result = upload_url_lambda.lambda_handler(event, None)

        return (
            result,
            json.loads(result["body"])
        )

    # TC-01: PDF hợp lệ
    def test_valid_pdf(self):
        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "content_type": "application/pdf",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 200)
        self.assertIn("upload_url", body)
        self.assertIn("s3_key", body)
        self.assertEqual(body["expires_in"], 300)

        mock_s3.generate_presigned_url.assert_called_once()

    # TC-02: Thiếu file_name
    def test_missing_file_name(self):
        result, body = self.call_lambda({
            "content_type": "application/pdf",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 400)
        self.assertIn("error", body)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-03: Thiếu content_type
    def test_missing_content_type(self):
        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-04: Thiếu file_size
    def test_missing_file_size(self):
        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "content_type": "application/pdf"
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-05: Không chấp nhận PNG
    def test_invalid_content_type(self):
        result, body = self.call_lambda({
            "file_name": "image.png",
            "content_type": "image/png",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            body["error"],
            "Only PDF files are allowed"
        )
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-06: Sai phần mở rộng
    def test_invalid_file_extension(self):
        result, body = self.call_lambda({
            "file_name": "document.txt",
            "content_type": "application/pdf",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-07: Filename chứa path traversal
    def test_path_traversal_filename(self):
        invalid_names = [
            "../evil.pdf",
            "./evil.pdf",
            "folder/document.pdf",
            "folder\\document.pdf",
            "evil\x00.pdf"
        ]

        for file_name in invalid_names:
            with self.subTest(file_name=file_name):
                result, body = self.call_lambda({
                    "file_name": file_name,
                    "content_type": "application/pdf",
                    "file_size": 1024
                })

                self.assertEqual(result["statusCode"], 400)

        mock_s3.generate_presigned_url.assert_not_called()

    # TC-08: File vượt quá 5 MB
    def test_file_too_large(self):
        result, body = self.call_lambda({
            "file_name": "large.pdf",
            "content_type": "application/pdf",
            "file_size": 5 * 1024 * 1024 + 1
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-09: File có kích thước 0 byte
    def test_zero_file_size(self):
        result, body = self.call_lambda({
            "file_name": "empty.pdf",
            "content_type": "application/pdf",
            "file_size": 0
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-10: Kích thước file là boolean
    def test_boolean_file_size(self):
        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "content_type": "application/pdf",
            "file_size": True
        })

        self.assertEqual(result["statusCode"], 400)
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-11: File đúng giới hạn 5 MB
    def test_maximum_file_size(self):
        result, body = self.call_lambda({
            "file_name": "maximum.pdf",
            "content_type": "application/pdf",
            "file_size": 5 * 1024 * 1024
        })

        self.assertEqual(result["statusCode"], 200)
        mock_s3.generate_presigned_url.assert_called_once()

    # TC-12: JSON không hợp lệ
    def test_invalid_json(self):
        result = upload_url_lambda.lambda_handler({
            "body": "{invalid json"
        }, None)

        body = json.loads(result["body"])

        self.assertEqual(result["statusCode"], 400)
        self.assertEqual(
            body["error"],
            "Invalid JSON request body"
        )
        mock_s3.generate_presigned_url.assert_not_called()

    # TC-13: S3 phát sinh lỗi
    def test_s3_error(self):
        mock_s3.generate_presigned_url.side_effect = Exception(
            "Simulated S3 error"
        )

        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "content_type": "application/pdf",
            "file_size": 1024
        })

        self.assertEqual(result["statusCode"], 500)
        self.assertEqual(
            body["error"],
            "Unable to generate upload URL"
        )

    # TC-14: Kiểm tra CORS
    def test_cors_headers(self):
        result, body = self.call_lambda({
            "file_name": "document.pdf",
            "content_type": "application/pdf",
            "file_size": 1024
        })

        self.assertEqual(
            result["headers"]["Access-Control-Allow-Origin"],
            "http://localhost:3000"
        )
        self.assertIn(
            "POST",
            result["headers"]["Access-Control-Allow-Methods"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
