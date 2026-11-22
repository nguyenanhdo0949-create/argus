"""
╔══════════════════════════════════════════════════════════╗
║  detectors/face_recognition.py — NHẬN DIỆN DANH TÍNH   ║
║                                                          ║
║  Đăng ký và xác thực khuôn mặt thí sinh bằng DeepFace. ║
║  Model: VGG-Face (97.4% accuracy trên LFW benchmark).   ║
╚══════════════════════════════════════════════════════════╝

DeepFace VGG-Face:
    - Kiến trúc: VGGNet (Oxford Visual Geometry Group) adapted cho face
    - Trained trên 2.6M ảnh khuôn mặt
    - Face verification: so sánh 2 khuôn mặt → % giống nhau
    - Face identification: tìm trong database → ai là ai?

Thuật toán:
    1. Phát hiện khuôn mặt trong ảnh
    2. Căn chỉnh khuôn mặt (align): xoay/scale để chuẩn hóa
    3. Trích xuất đặc trưng (embedding): 2048-dim vector
    4. So sánh vector bằng cosine distance:
       distance = 1 - (A·B) / (|A||B|)
       distance = 0   → giống hệt
       distance = 1   → hoàn toàn khác
    5. confidence = 1 - distance
       confidence ≥ threshold → matched

DeepFace.find() vs DeepFace.verify():
    - verify(): so sánh 2 ảnh → True/False
    - find():   tìm trong thư mục → trả về DataFrame với kết quả khớp nhất
    → Dùng find() vì có thể có nhiều thí sinh trong face_db
"""
import os
os.environ["PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"] = "python"

import cv2      # Đọc/ghi ảnh
import logging
import numpy as np
import config

logger = logging.getLogger(__name__)


class FaceRecognizer:
    """
    Đăng ký và xác thực khuôn mặt thí sinh.

    Workflow:
        1. Đăng ký: register_face() → lưu ảnh vào face_db/
        2. Xác thực: verify() → DeepFace.find() → khớp với face_db
        3. Xóa: delete_face() → xóa ảnh + cache
    """

    def __init__(self):
        self.face_db_dir = config.FACE_DB_DIR      # Đường dẫn thư mục lưu ảnh mặt
        self.threshold   = config.FACE_MATCH_THRESHOLD  # Ngưỡng confidence (0.6)
        os.makedirs(self.face_db_dir, exist_ok=True)  # Tạo thư mục nếu chưa có

    def register_face(self, frame, student_code: str, student_name: str) -> str:
        """
        Đăng ký khuôn mặt thí sinh: lưu ảnh vào face_db/.

        Quy ước đặt tên file: {student_code}.jpg
            → Khi tìm thấy khớp, lấy tên file → suy ra student_code
            → Không cần bảng ánh xạ riêng

        Args:
            frame:        numpy array BGR (ảnh khuôn mặt từ webcam)
            student_code: mã sinh viên (ví dụ "SV001") → dùng làm tên file
            student_name: họ tên (chỉ dùng để ghi log)

        Returns:
            str: đường dẫn file ảnh đã lưu (ví dụ "face_db/SV001.jpg")
        """
        img_path = os.path.join(self.face_db_dir, f"{student_code}.jpg")
        cv2.imwrite(img_path, frame)  # Ghi frame thành file JPEG
        logger.info("Đăng ký khuôn mặt: %s (%s)", student_name, student_code)
        return img_path

    def verify(self, frame) -> dict:
        """
        Xác thực khuôn mặt: so sánh frame hiện tại với tất cả ảnh trong face_db.

        Quy trình DeepFace.find():
            1. Nhận ảnh input (frame camera)
            2. Duyệt qua tất cả ảnh trong face_db/
            3. Tính cosine distance giữa input và mỗi ảnh trong DB
            4. Trả về DataFrame pandas, sắp xếp theo distance tăng dần
            5. Lấy hàng đầu tiên (best match)

        Lần đầu chạy: DeepFace build "representations" (cache vector của ảnh DB)
                       → Lưu file representations_vgg_face.pkl
                       → Từ lần sau load từ cache → nhanh hơn nhiều

        Args:
            frame: numpy array BGR (frame camera tại thời điểm verify)

        Returns:
            dict:
                matched      (bool):  True nếu khớp với confidence >= threshold
                student_code (str):   mã sinh viên nếu khớp (rỗng nếu không)
                confidence   (float): độ tin cậy [0..1] (= 1 - distance)
                message      (str):   mô tả kết quả (hiển thị trên video overlay)
        """
        result = {
            "matched":      False,
            "student_code": "",
            "confidence":   0.0,
            "message":      "Không có dữ liệu khuôn mặt",
        }

        # Kiểm tra có ảnh trong face_db không
        face_files = [
            f for f in os.listdir(self.face_db_dir)
            if f.lower().endswith(('.jpg', '.png', '.jpeg'))
        ]
        if not face_files:
            return result  # Chưa đăng ký ai → không cần verify

        try:
            from deepface import DeepFace

            # DeepFace.find(): tìm khuôn mặt khớp nhất trong database
            dfs = DeepFace.find(
                img_path        = frame,           # Ảnh input (numpy array BGR)
                db_path         = self.face_db_dir, # Thư mục chứa ảnh DB
                model_name      = "VGG-Face",       # Model nhận diện (97.4% accuracy)
                enforce_detection = False,           # Không raise lỗi nếu không thấy mặt
                silent          = True,              # Tắt log của DeepFace
            )

            # dfs: list of DataFrame (1 DataFrame per detected face)
            # dfs[0]: DataFrame kết quả cho khuôn mặt đầu tiên
            # dfs[0].iloc[0]: hàng đầu tiên = best match (distance nhỏ nhất)
            if dfs and len(dfs) > 0 and len(dfs[0]) > 0:
                best = dfs[0].iloc[0]  # Best match

                # Lấy đường dẫn file ảnh khớp nhất
                identity_path = best.get("identity", "")

                # Lấy distance (metric đo sự khác biệt)
                # Tên cột thay đổi tùy phiên bản DeepFace → thử cả 2 tên
                distance = (
                    best.get("distance", 1.0)
                    if "distance" in best
                    else best.get("VGG-Face_cosine", 1.0)
                )

                # Trích xuất student_code từ tên file
                # identity_path = "face_db/SV001.jpg" → basename = "SV001.jpg" → stem = "SV001"
                filename     = os.path.basename(identity_path)
                student_code = os.path.splitext(filename)[0]  # Bỏ đuôi .jpg → "SV001"

                # Tính confidence: 1.0 - distance (cosine distance: 0=giống, 1=khác)
                # max(0, ...): đảm bảo không âm (phòng trường hợp distance > 1)
                confidence = max(0, 1.0 - distance)

                if confidence >= self.threshold:
                    # Confidence đủ cao → xác nhận đây là thí sinh đã đăng ký
                    result["matched"]      = True
                    result["student_code"] = student_code
                    result["confidence"]   = round(confidence, 3)
                    result["message"]      = f"Xác thực: {student_code} ({confidence:.0%})"
                else:
                    # Khuôn mặt lạ → cảnh báo UNKNOWN_FACE
                    result["message"] = f"Không khớp (confidence: {confidence:.0%})"
            else:
                result["message"] = "Không tìm thấy khuôn mặt khớp"

        except Exception as e:
            logger.error("Face recognition error: %s", e)
            result["message"] = f"Lỗi nhận diện: {str(e)[:50]}"

        return result

    def get_registered_faces(self) -> list:
        """
        Liệt kê tất cả khuôn mặt đã đăng ký trong face_db/.

        Returns:
            list of dict: [{student_code, image_path}, ...]
        """
        faces = []
        if not os.path.exists(self.face_db_dir):
            return faces
        for f in os.listdir(self.face_db_dir):
            if f.lower().endswith(('.jpg', '.png', '.jpeg')):
                code = os.path.splitext(f)[0]  # Tên file không đuôi = student_code
                faces.append({
                    "student_code": code,
                    "image_path":   os.path.join(self.face_db_dir, f),
                })
        return faces

    def delete_face(self, student_code: str) -> bool:
        """
        Xóa khuôn mặt đã đăng ký.

        Quan trọng: cũng xóa file cache "representations_vgg_face.pkl"
        Vì DeepFace cache vector embedding → nếu xóa ảnh mà không xóa cache,
        cache cũ vẫn còn vector của ảnh đã xóa → kết quả không chính xác.

        Args:
            student_code: mã sinh viên cần xóa

        Returns:
            True nếu xóa thành công, False nếu không tìm thấy
        """
        for ext in ['.jpg', '.png', '.jpeg']:
            path = os.path.join(self.face_db_dir, f"{student_code}{ext}")
            if os.path.exists(path):
                os.remove(path)

                # Xóa file cache representations (nếu tồn tại)
                # DeepFace tự tạo lại cache này lần verify tiếp theo
                rep_path = os.path.join(self.face_db_dir, "representations_vgg_face.pkl")
                if os.path.exists(rep_path):
                    os.remove(rep_path)

                logger.info("Đã xóa khuôn mặt: %s", student_code)
                return True
        return False  # Không tìm thấy file với student_code này
