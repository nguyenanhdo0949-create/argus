"""
╔══════════════════════════════════════════════════════════╗
║  detectors/face_mesh.py — FACE MESH + HEAD POSE         ║
║                                                          ║
║  Phát hiện khuôn mặt và ước lượng góc đầu 3D.          ║
║  Công nghệ: MediaPipe FaceMesh + OpenCV solvePnP        ║
╚══════════════════════════════════════════════════════════╝

Giải thích thuật toán Head Pose Estimation (solvePnP):
    1. MediaPipe cung cấp 468 landmark 2D (x,y) trong ảnh
    2. Ta chọn 6 điểm landmark đặc trưng (mũi, cằm, mắt, miệng)
    3. Các điểm này có tọa độ 3D thực trong không gian mặt người (FACE_3D_REF)
    4. solvePnP giải bài toán PnP (Perspective-n-Point):
       "Tìm vị trí và hướng camera trong 3D space để chiếu
        các điểm 3D thực thành các điểm 2D quan sát được"
    5. Kết quả: rotation vector (rvec) → chuyển đổi → góc Euler (Pitch/Yaw/Roll)

PnP = Perspective-n-Point: bài toán cơ bản trong Computer Vision
"""

import cv2      # OpenCV: solvePnP, Rodrigues, RQDecomp3x3, vẽ
import numpy as np  # NumPy: array cho landmark coordinates

# MediaPipe solutions
import mediapipe.python.solutions.face_mesh      as mp_face_mesh    # Face Mesh 468 landmarks
import mediapipe.python.solutions.face_detection as mp_face_detect  # Face Detection (đơn giản hơn, nhanh hơn)
import mediapipe.python.solutions.drawing_utils  as mp_draw         # Vẽ landmarks lên ảnh

# ══════════════════════════════════════════════════════════
#  ĐIỂM THAM CHIẾU 3D (FACE 3D MODEL)
# ══════════════════════════════════════════════════════════
# Tọa độ 3D (mm) của 6 điểm trên khuôn mặt người trung bình.
# Đây là "khuôn mặt chuẩn" trong không gian 3D.
# Nguồn: nghiên cứu anthropometric face model.
#
# Trục tọa độ: X=ngang (trái-phải), Y=dọc (trên-xuống), Z=sâu (vào/ra)
FACE_3D_REF = np.array([
    [0.0,    0.0,    0.0   ],   # Điểm 0: đầu mũi (gốc tọa độ)
    [0.0,   -330.0, -65.0  ],   # Điểm 1: cằm
    [-225.0, 170.0, -135.0 ],   # Điểm 2: mắt trái ngoài
    [225.0,  170.0, -135.0 ],   # Điểm 3: mắt phải ngoài
    [-150.0,-150.0, -125.0 ],   # Điểm 4: khóe miệng trái
    [150.0, -150.0, -125.0 ],   # Điểm 5: khóe miệng phải
], dtype=np.float64)

# Chỉ số landmark MediaPipe tương ứng với 6 điểm 3D trên
# Tra cứu tại: https://mediapipe.dev/solutions/face_mesh
FACE_LM_IDX = [
    1,    # Đầu mũi
    152,  # Cằm (điểm thấp nhất khuôn mặt)
    33,   # Góc mắt trái ngoài
    263,  # Góc mắt phải ngoài
    61,   # Khóe miệng trái
    291,  # Khóe miệng phải
]


class FaceMeshDetector:
    """
    Detector kết hợp 2 chức năng:
        1. Face Mesh: 468 landmarks 3D → dùng cho Head Pose, Gaze, Lip
        2. Face Detection: đếm số khuôn mặt → dùng để alert NO_FACE/MULTIPLE_FACES

    Lý do dùng 2 model riêng:
        - FaceMesh: chính xác, 468 điểm, nhưng chỉ track 1-2 mặt
        - FaceDetection: nhanh hơn, đếm được nhiều mặt
    """

    def __init__(self, max_faces=2, detection_conf=0.6, tracking_conf=0.5):
        """
        Khởi tạo 2 MediaPipe models.

        Args:
            max_faces:      Số mặt tối đa FaceMesh track đồng thời (giới hạn RAM/CPU)
            detection_conf: Confidence tối thiểu để phát hiện mặt lần đầu [0..1]
            tracking_conf:  Confidence tối thiểu để tiếp tục track [0..1]
        """
        # FaceMesh: phân tích chi tiết 468 điểm trên khuôn mặt
        self.face_mesh = mp_face_mesh.FaceMesh(
            max_num_faces       = max_faces,       # Tối đa 2 mặt (đủ để phát hiện MULTIPLE_FACES)
            refine_landmarks    = True,             # Bật tính năng refine → tính thêm iris landmarks (468+10)
            min_detection_confidence = detection_conf,
            min_tracking_confidence  = tracking_conf,
        )

        # FaceDetection: phát hiện và đếm mặt nhanh hơn
        self.face_detect = mp_face_detect.FaceDetection(
            model_selection = 1,   # 0=gần (<2m), 1=xa (>2m) — dùng 1 cho phòng thi
            min_detection_confidence = detection_conf,
        )

    def process(self, rgb_frame):
        """
        Xử lý 1 frame RGB, trả về dict kết quả.

        Args:
            rgb_frame: numpy array RGB (H, W, 3)
                       LƯU Ý: MediaPipe yêu cầu RGB, không phải BGR của OpenCV

        Returns:
            dict:
                face_count   (int):   số khuôn mặt phát hiện
                landmarks    (list):  468 landmark objects (hoặc None nếu không có mặt)
                head_pose    (tuple): (pitch, yaw, roll) đơn vị độ
                mesh_results (obj):   raw MediaPipe results để vẽ
        """
        h, w = rgb_frame.shape[:2]

        # Chạy cả 2 model trên cùng frame
        mesh_results   = self.face_mesh.process(rgb_frame)    # FaceMesh
        detect_results = self.face_detect.process(rgb_frame)  # FaceDetection

        # Đếm số khuôn mặt từ FaceDetection (chính xác hơn khi có nhiều mặt)
        face_count = len(detect_results.detections) if detect_results.detections else 0

        # Mặc định: không có landmark, pose về 0
        landmarks = None
        head_pose = (0.0, 0.0, 0.0)

        # Lấy landmarks của khuôn mặt đầu tiên (index 0) nếu có
        if mesh_results and mesh_results.multi_face_landmarks:
            landmarks = mesh_results.multi_face_landmarks[0].landmark
            # Ước lượng góc đầu từ 468 landmarks này
            head_pose = self._estimate_head_pose(landmarks, w, h)

        return {
            "face_count":   face_count,
            "landmarks":    landmarks,
            "head_pose":    head_pose,
            "mesh_results": mesh_results,
        }

    def _estimate_head_pose(self, landmarks, w, h):
        """
        Ước lượng góc đầu 3D bằng thuật toán solvePnP.

        Thuật toán:
            1. Chuyển 6 landmark 2D (tọa độ ảnh pixel) → array numpy
            2. Xây dựng camera matrix (ma trận nội tham số camera)
            3. Gọi solvePnP → lấy rotation vector (rvec)
            4. Rodrigues: rvec → rotation matrix (3x3)
            5. RQDecomp3x3: rotation matrix → góc Euler (Pitch, Yaw, Roll)

        Args:
            landmarks: danh sách 468 landmark objects (có .x, .y là tọa độ chuẩn hóa [0..1])
            w, h: chiều rộng và cao của frame (pixel)

        Returns:
            (pitch, yaw, roll): tuple float, đơn vị độ
                pitch: gật đầu lên/xuống
                yaw:   quay trái/phải (quan trọng nhất để phát hiện gian lận)
                roll:  nghiêng đầu trái/phải
        """
        # Bước 1: Lấy tọa độ pixel của 6 điểm landmark
        # landmarks[i].x, .y là tọa độ chuẩn hóa [0..1] → nhân w,h để ra pixel
        pts_2d = np.array(
            [[landmarks[i].x * w, landmarks[i].y * h] for i in FACE_LM_IDX],
            dtype=np.float64,
        )

        # Bước 2: Ma trận nội tham số camera (camera intrinsic matrix)
        # Giả sử camera có focal length = w (đơn giản hóa, đủ chính xác cho demo)
        # Ma trận: [[fx, 0, cx], [0, fy, cy], [0, 0, 1]]
        # fx=fy=w: focal length; cx=w/2, cy=h/2: principal point (tâm ảnh)
        cam_matrix = np.array([
            [w,   0,   w / 2],
            [0,   w,   h / 2],
            [0,   0,   1    ],
        ], dtype=np.float64)

        # Bỏ qua distortion (méo ống kính) → đơn giản hóa, vẫn đủ chính xác
        dist_coeffs = np.zeros((4, 1))

        # Bước 3: solvePnP — thuật toán ITERATIVE (chính xác nhất trong các lựa chọn)
        # Input:  FACE_3D_REF (6 điểm 3D), pts_2d (6 điểm 2D tương ứng)
        # Output: rvec (rotation vector 3D), tvec (translation vector, không dùng)
        ok, rvec, _ = cv2.solvePnP(
            FACE_3D_REF, pts_2d, cam_matrix, dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
        if not ok:
            return 0.0, 0.0, 0.0  # Fail → trả về 0

        # Bước 4: Rodrigues — chuyển rotation vector → rotation matrix (3x3)
        # rvec là vector compact (3,1), rmat là full matrix (3,3)
        rmat, _ = cv2.Rodrigues(rvec)

        # Bước 5: RQDecomp3x3 — phân tích rotation matrix → góc Euler
        # Trả về angles (đã là độ trong OpenCV)
        angles, *_ = cv2.RQDecomp3x3(rmat)
        
        # OpenCV RQDecomp3x3 trả về độ, nhưng do hệ trục 3D có thể bị xoay 180 độ
        # so với hệ trục 2D camera, ta lấy normalize về khoảng [-180, 180]
        pitch, yaw, roll = angles
        
        # Tùy hệ trục 3D REF, có thể pitch/yaw bị lật hoặc quay quanh 180.
        # Ở đây hệ trục 3D (mắt y=170, cằm y=-330) ngược với 2D (y xuống)
        # Nếu pitch quanh -180, ta đưa nó về 0 (nhìn thẳng)
        if pitch < -90: pitch += 180
        elif pitch > 90: pitch -= 180
        
        if yaw < -90: yaw += 180
        elif yaw > 90: yaw -= 180
        
        return pitch, yaw, roll

    def draw(self, frame, mesh_results):
        """
        Vẽ Face Mesh contours (viền khuôn mặt) lên frame.

        FACEMESH_CONTOURS: chỉ vẽ các đường contour (mắt, miệng, mũi, viền mặt)
        thay vì tất cả 468 điểm → đẹp hơn và nhẹ hơn.

        Args:
            frame:        numpy array BGR để vẽ lên
            mesh_results: raw MediaPipe FaceMesh results

        Returns:
            frame đã vẽ
        """
        if mesh_results and mesh_results.multi_face_landmarks:
            for flm in mesh_results.multi_face_landmarks:
                mp_draw.draw_landmarks(
                    frame, flm,
                    mp_face_mesh.FACEMESH_CONTOURS,  # Chỉ vẽ contour, không vẽ tất cả điểm
                    # DrawingSpec: cấu hình màu sắc và kích thước điểm/nét
                    mp_draw.DrawingSpec(color=(0, 200, 100), thickness=1, circle_radius=1),  # Điểm
                    mp_draw.DrawingSpec(color=(0, 150, 80),  thickness=1),                   # Nét nối
                )
        return frame
