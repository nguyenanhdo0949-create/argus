"""
╔══════════════════════════════════════════════════════════╗
║  database.py — SQLITE DATABASE LAYER                    ║
║                                                          ║
║  Tất cả thao tác CRUD với SQLite database.              ║
║  Schema: users, students, exam_sessions, violations,    ║
║          audit_log                                       ║
╚══════════════════════════════════════════════════════════╝

Thiết kế database:
    ┌─────────┐   ┌──────────────┐   ┌────────────┐
    │  users  │   │   students   │   │exam_sessions│
    │---------│   │--------------│   │------------|
    │id       │   │id            │   │id           │
    │username │   │student_code  │   │title        │
    │password │   │full_name     │◄──│student_id   │
    │full_name│   │face_image    │   │status       │
    │role     │   │created_at    │   │risk_score   │
    └─────────┘   └──────────────┘   └──────┬──────┘
                                             │
                                    ┌────────▼──────┐
                                    │  violations   │
                                    │---------------|
                                    │id             │
                                    │session_id (FK)│
                                    │type           │
                                    │severity       │
                                    │image_path     │
                                    │emotion        │
                                    │head_yaw       │
                                    │gaze_score     │
                                    └───────────────┘

SQLite WAL Mode:
    WAL = Write-Ahead Logging
    - Nhiều reader có thể đọc cùng lúc với 1 writer
    - Không lock database khi ghi → hiệu năng tốt hơn
    - Phù hợp cho use case: camera thread ghi violations + web thread đọc để hiển thị

Foreign Keys:
    SQLite mặc định không enforce FK → phải bật với PRAGMA foreign_keys=ON
"""
import sqlite3    # Thư viện SQLite chuẩn của Python (không cần cài thêm)
import os
import logging
from werkzeug.security import generate_password_hash  # Bcrypt hash mật khẩu
import config

logger = logging.getLogger(__name__)


def get_db():
    """
    Tạo và trả về một kết nối SQLite mới.

    Design: tạo kết nối mới mỗi lần thay vì dùng connection pool.
    Lý do: SQLite connection không thread-safe → mỗi thread cần connection riêng.
    → Mỗi hàm gọi get_db(), dùng xong phải close().

    conn.row_factory = sqlite3.Row:
        Mặc định SQLite trả về tuple → khó đọc.
        sqlite3.Row cho phép truy cập cột theo tên: row["id"], row["username"]
        Cũng hỗ trợ dict(row) để chuyển thành dict.

    Returns:
        sqlite3.Connection: kết nối mới với WAL mode và FK enabled
    """
    conn = sqlite3.connect(config.DATABASE_PATH)
    conn.row_factory = sqlite3.Row   # Cho phép truy cập bằng tên cột
    conn.execute("PRAGMA journal_mode=WAL")    # Bật WAL mode
    conn.execute("PRAGMA foreign_keys=ON")     # Bật kiểm tra foreign key
    return conn


def init_db():
    """
    Khởi tạo database: tạo bảng nếu chưa có, thêm admin mặc định.

    Dùng "CREATE TABLE IF NOT EXISTS":
        → An toàn khi gọi nhiều lần (restart app)
        → Không xóa dữ liệu hiện có

    Gọi từ app.py khi khởi động.
    """
    os.makedirs(os.path.dirname(config.DATABASE_PATH), exist_ok=True)
    conn   = get_db()
    cursor = conn.cursor()

    # ── Bảng users: tài khoản admin/giám thị ──
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            username    TEXT UNIQUE NOT NULL,
            password    TEXT NOT NULL,
            full_name   TEXT DEFAULT '',
            role        TEXT DEFAULT 'admin',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # AUTOINCREMENT: tự tăng ID, không tái sử dụng ID đã xóa
    # UNIQUE NOT NULL: mỗi username chỉ xuất hiện 1 lần, không được null
    # DEFAULT CURRENT_TIMESTAMP: tự điền thời gian hiện tại nếu không truyền

    # ── Bảng students: thông tin thí sinh ──
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS students (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            student_code TEXT UNIQUE NOT NULL,
            full_name    TEXT NOT NULL,
            face_image   TEXT DEFAULT '',
            face_encoding TEXT DEFAULT '',
            created_at   TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # face_image: đường dẫn ảnh khuôn mặt đã đăng ký (face_db/SV001.jpg)
    # face_encoding: reserved cho tương lai (lưu embedding vector)

    # ── Bảng exam_sessions: phiên thi ──
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS exam_sessions (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            title            TEXT NOT NULL,
            student_id       INTEGER,
            status           TEXT DEFAULT 'active',
            started_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ended_at         TIMESTAMP,
            total_violations INTEGER DEFAULT 0,
            risk_score       REAL DEFAULT 0.0,
            notes            TEXT DEFAULT '',
            FOREIGN KEY (student_id) REFERENCES students(id)
        )
    """)
    # status: 'active' (đang thi) hoặc 'ended' (đã kết thúc)
    # FOREIGN KEY: student_id phải là id tồn tại trong bảng students

    # Migration: Tự động bổ sung cột risk_score nếu bảng exam_sessions cũ chưa có
    cursor.execute("PRAGMA table_info(exam_sessions)")
    columns = [col[1] for col in cursor.fetchall()]
    if "risk_score" not in columns:
        cursor.execute("ALTER TABLE exam_sessions ADD COLUMN risk_score REAL DEFAULT 0.0")
        logger.info("Đã chạy migration: Thêm cột risk_score vào bảng exam_sessions")

    # ── Bảng violations: chi tiết từng vi phạm ──
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS violations (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id  INTEGER,
            type        TEXT NOT NULL,
            severity    TEXT DEFAULT 'warning',
            image_path  TEXT DEFAULT '',
            video_path  TEXT DEFAULT '',
            emotion     TEXT DEFAULT '',
            head_yaw    REAL DEFAULT 0.0,
            gaze_score  REAL DEFAULT 0.0,
            details     TEXT DEFAULT '',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (session_id) REFERENCES exam_sessions(id)
        )
    """)
    # type: mã vi phạm (NO_FACE, PHONE_DETECTED, v.v.)
    # severity: 'warning' hoặc 'danger'
    # emotion, head_yaw, gaze_score: context khi vi phạm xảy ra
    # image_path: đường dẫn ảnh bằng chứng

    # ── Bảng audit_log: ghi nhận hành động admin ──
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id     INTEGER,
            action      TEXT NOT NULL,
            details     TEXT DEFAULT '',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # ── Tạo admin mặc định nếu chưa có ──
    existing = cursor.execute(
        "SELECT id FROM users WHERE username = ?",
        (config.DEFAULT_ADMIN_USERNAME,)
    ).fetchone()

    if not existing:
        cursor.execute(
            "INSERT INTO users (username, password, full_name, role) VALUES (?, ?, ?, ?)",
            (
                config.DEFAULT_ADMIN_USERNAME,
                generate_password_hash(config.DEFAULT_ADMIN_PASSWORD),  # Hash bcrypt trước khi lưu
                "Administrator",
                "admin",
            )
        )
        logger.info("Tạo tài khoản admin mặc định: admin / admin123")

    conn.commit()  # Lưu tất cả thay đổi vào file
    conn.close()
    logger.info("Database đã khởi tạo: %s", config.DATABASE_PATH)


# ══════════════════════════════════════════════════════════
#  CRUD HELPERS — STUDENT
# ══════════════════════════════════════════════════════════

def add_student(student_code: str, full_name: str, face_image: str = "") -> int:
    """
    Thêm thí sinh mới vào database.

    Returns:
        int: ID của thí sinh vừa thêm (lastrowid)
    """
    conn = get_db()
    # Parameterized query (?): tránh SQL Injection
    cursor = conn.execute(
        "INSERT INTO students (student_code, full_name, face_image) VALUES (?, ?, ?)",
        (student_code, full_name, face_image)
    )
    conn.commit()
    sid = cursor.lastrowid  # ID tự động tăng của row vừa insert
    conn.close()
    return sid


def get_all_students():
    """
    Lấy danh sách tất cả thí sinh, sắp xếp mới nhất trước.

    Returns:
        list of dict: mỗi dict = 1 thí sinh
    """
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM students ORDER BY created_at DESC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]  # sqlite3.Row → dict để dễ dùng trong Jinja2/JSON


def get_student(student_id: int):
    """Lấy 1 thí sinh theo ID. Trả về None nếu không tìm thấy."""
    conn = get_db()
    row  = conn.execute(
        "SELECT * FROM students WHERE id = ?", (student_id,)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def delete_student(student_id: int):
    """Xóa thí sinh khỏi database (kéo theo xóa các phiên thi của thí sinh đó)."""
    conn = get_db()
    
    # 1. Lấy tất cả session_id của thí sinh này
    sessions = conn.execute("SELECT id FROM exam_sessions WHERE student_id = ?", (student_id,)).fetchall()
    session_ids = [s["id"] for s in sessions]
    
    # 2. Xóa tất cả violations thuộc các session đó
    for sid in session_ids:
        conn.execute("DELETE FROM violations WHERE session_id = ?", (sid,))
        
    # 3. Xóa tất cả sessions
    conn.execute("DELETE FROM exam_sessions WHERE student_id = ?", (student_id,))
    
    # 4. Xóa student
    conn.execute("DELETE FROM students WHERE id = ?", (student_id,))
    
    conn.commit()
    conn.close()


# ══════════════════════════════════════════════════════════
#  CRUD HELPERS — EXAM SESSIONS
# ══════════════════════════════════════════════════════════

def create_session(title: str, student_id: int = None) -> int:
    """
    Tạo phiên thi mới.

    Args:
        title:      tên phiên thi
        student_id: ID thí sinh tham gia (có thể None nếu chưa chọn)

    Returns:
        int: ID phiên thi mới tạo
    """
    conn = get_db()
    cursor = conn.execute(
        "INSERT INTO exam_sessions (title, student_id) VALUES (?, ?)",
        (title, student_id)
    )
    conn.commit()
    sid = cursor.lastrowid
    conn.close()
    return sid


def end_session(session_id: int, final_risk_score: float = 0.0):
    """
    Kết thúc phiên thi.
    """
    conn = get_db()
    conn.execute("""
        UPDATE exam_sessions
        SET status = 'ended', ended_at = CURRENT_TIMESTAMP, risk_score = ?
        WHERE id = ?
    """, (final_risk_score, session_id))
    conn.commit()
    conn.close()


def delete_session(session_id: int):
    """Xóa một phiên thi và toàn bộ vi phạm của phiên đó."""
    conn = get_db()
    conn.execute("DELETE FROM violations WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM exam_sessions WHERE id = ?", (session_id,))
    conn.commit()
    conn.close()


def get_active_session():
    """
    Lấy phiên thi đang active (status='active').
    Nếu có nhiều phiên active → lấy phiên mới nhất.

    Gọi bởi: gen_frames() mỗi 100 frame để kiểm tra phiên mới.

    Returns:
        dict: phiên thi active, hoặc None nếu không có
    """
    conn = get_db()
    row  = conn.execute(
        "SELECT * FROM exam_sessions WHERE status = 'active' ORDER BY started_at DESC LIMIT 1"
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_all_sessions():
    """
    Lấy tất cả phiên thi, JOIN với students để có tên thí sinh.
    Subquery đếm violation_count cho từng session.

    SQL JOIN:
        exam_sessions LEFT JOIN students → ghép thông tin thí sinh
        LEFT JOIN: giữ session kể cả khi không có student (student_id = NULL)

    Returns:
        list of dict: phiên thi kèm thông tin thí sinh và số vi phạm
    """
    conn = get_db()
    rows = conn.execute("""
        SELECT es.*, s.full_name as student_name, s.student_code,
               (SELECT COUNT(*) FROM violations v WHERE v.session_id = es.id) as violation_count
        FROM exam_sessions es
        LEFT JOIN students s ON es.student_id = s.id
        ORDER BY es.started_at DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_session(session_id: int):
    """Lấy 1 phiên thi theo ID, kèm thông tin thí sinh."""
    conn = get_db()
    row  = conn.execute("""
        SELECT es.*, s.full_name as student_name, s.student_code
        FROM exam_sessions es
        LEFT JOIN students s ON es.student_id = s.id
        WHERE es.id = ?
    """, (session_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


# ══════════════════════════════════════════════════════════
#  CRUD HELPERS — VIOLATIONS
# ══════════════════════════════════════════════════════════

def add_violation(session_id: int, vtype: str, severity: str = "warning",
                  image_path: str = "", video_path: str = "",
                  emotion: str = "", head_yaw: float = 0.0,
                  gaze_score: float = 0.0, details: str = ""):
    """
    Ghi 1 vi phạm vào database + tăng total_violations của session.

    Gọi bởi FrameProcessor.save_violation() mỗi khi phát hiện vi phạm.

    Args:
        session_id:  ID phiên thi đang active
        vtype:       mã vi phạm (NO_FACE, PHONE_DETECTED, v.v.)
        severity:    'warning' hoặc 'danger'
        image_path:  đường dẫn ảnh bằng chứng (violations/PHONE_...jpg)
        video_path:  đường dẫn video (hiện chưa dùng)
        emotion:     cảm xúc thí sinh tại thời điểm vi phạm
        head_yaw:    góc yaw đầu (độ) tại thời điểm vi phạm
        gaze_score:  gaze deviation [0..1] tại thời điểm vi phạm
    """
    conn = get_db()
    conn.execute(
        """INSERT INTO violations
           (session_id, type, severity, image_path, video_path, emotion, head_yaw, gaze_score, details)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (session_id, vtype, severity, image_path, video_path, emotion, head_yaw, gaze_score, details)
    )
    # Tăng total_violations của session lên 1
    # UPDATE ... SET col = col + 1: atomic increment (an toàn với concurrent access)
    conn.execute(
        "UPDATE exam_sessions SET total_violations = total_violations + 1 WHERE id = ?",
        (session_id,)
    )
    conn.commit()
    conn.close()


def get_violations(session_id: int = None):
    """
    Lấy danh sách vi phạm.

    Args:
        session_id: None → lấy 200 vi phạm gần nhất toàn hệ thống
                    int  → lấy tất cả vi phạm của phiên đó

    Returns:
        list of dict: vi phạm sắp xếp mới nhất trước
    """
    conn = get_db()
    if session_id:
        rows = conn.execute(
            "SELECT * FROM violations WHERE session_id = ? ORDER BY created_at DESC",
            (session_id,)
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM violations ORDER BY created_at DESC LIMIT 200"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_violation_timeline(session_id: int) -> list:
    """
    Lấy số vi phạm theo từng phút — dữ liệu cho Chart.js timeline chart.

    SQL GROUP BY strftime('%H:%M', created_at):
        Nhóm các vi phạm xảy ra cùng phút → đếm số lượng mỗi phút

    Ví dụ output:
        [{"minute": "08:12", "count": 3}, {"minute": "08:15", "count": 1}, ...]

    Returns:
        list of dict: [{minute, count}, ...]
    """
    conn = get_db()
    rows = conn.execute("""
        SELECT
            strftime('%H:%M', created_at) as minute,
            COUNT(*) as count
        FROM violations
        WHERE session_id = ?
        GROUP BY strftime('%H:%M', created_at)
        ORDER BY created_at
    """, (session_id,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_violation_type_distribution(session_id: int = None) -> list:
    """
    Lấy phân bố loại vi phạm — dữ liệu cho Chart.js donut chart.

    Returns:
        list of dict: [{type, count}, ...] sắp xếp theo count giảm dần
    """
    conn = get_db()
    if session_id:
        rows = conn.execute("""
            SELECT type, COUNT(*) as count
            FROM violations WHERE session_id = ?
            GROUP BY type ORDER BY count DESC
        """, (session_id,)).fetchall()
    else:
        rows = conn.execute("""
            SELECT type, COUNT(*) as count
            FROM violations
            GROUP BY type ORDER BY count DESC
        """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_session_report(session_id: int) -> dict:
    """
    Tổng hợp đầy đủ thông tin phiên thi để xuất báo cáo.

    Tính duration từ started_at và ended_at:
        Dùng datetime.strptime để parse chuỗi thời gian SQLite
        → timedelta → phút và giây

    Returns:
        dict chứa: session info, violations list, timeline, type_distribution,
                   duration string, tổng số vi phạm, số danger, số warning
    """
    session = get_session(session_id)
    if not session:
        return {}

    violations  = get_violations(session_id)
    timeline    = get_violation_timeline(session_id)
    type_dist   = get_violation_type_distribution(session_id)

    # Tính thời lượng phiên thi
    duration_str = "N/A"
    if session.get("started_at") and session.get("ended_at"):
        try:
            from datetime import datetime
            fmt   = "%Y-%m-%d %H:%M:%S"
            start = datetime.strptime(session["started_at"][:19], fmt)
            end   = datetime.strptime(session["ended_at"][:19],   fmt)
            delta = end - start
            mins  = int(delta.total_seconds() // 60)
            secs  = int(delta.total_seconds() % 60)
            duration_str = f"{mins} phút {secs} giây"
        except Exception:
            pass

    return {
        "session":           session,
        "violations":        violations,
        "timeline":          timeline,
        "type_distribution": type_dist,
        "duration":          duration_str,
        "total_violations":  len(violations),
        "danger_count":  sum(1 for v in violations if v["severity"] == "danger"),
        "warning_count": sum(1 for v in violations if v["severity"] == "warning"),
    }


def update_session_risk(session_id: int, risk_score: float):
    """
    Cập nhật Risk Score của phiên thi vào database.

    Gọi bởi FrameProcessor mỗi 150 frame (≈5 giây)
    → Phục vụ tính năng xem Risk Score lịch sử trong báo cáo.
    """
    conn = get_db()
    conn.execute(
        "UPDATE exam_sessions SET risk_score = ? WHERE id = ?",
        (round(risk_score, 1), session_id)
    )
    conn.commit()
    conn.close()


def get_stats():
    """
    Lấy thống kê tổng quan cho trang Admin dashboard.

    Dùng multiple queries thay vì 1 query phức tạp:
        → Dễ đọc hơn, dễ debug, SQLite optimizer xử lý tốt

    Returns:
        dict:
            total_sessions:   int — tổng phiên thi
            total_violations: int — tổng vi phạm
            total_students:   int — tổng thí sinh
            active_sessions:  int — phiên đang thi
            violation_types:  list — phân bố theo loại
            recent_violations: list — 10 vi phạm gần nhất
    """
    conn = get_db()

    total_sessions   = conn.execute("SELECT COUNT(*) FROM exam_sessions").fetchone()[0]
    total_violations = conn.execute("SELECT COUNT(*) FROM violations").fetchone()[0]
    total_students   = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    active_sessions  = conn.execute(
        "SELECT COUNT(*) FROM exam_sessions WHERE status='active'"
    ).fetchone()[0]

    violation_types = conn.execute("""
        SELECT type, COUNT(*) as count FROM violations
        GROUP BY type ORDER BY count DESC
    """).fetchall()

    # JOIN với exam_sessions để lấy tên phiên thi của mỗi vi phạm
    recent_violations = conn.execute("""
        SELECT v.*, es.title as session_title
        FROM violations v
        LEFT JOIN exam_sessions es ON v.session_id = es.id
        ORDER BY v.created_at DESC LIMIT 10
    """).fetchall()

    conn.close()
    return {
        "total_sessions":    total_sessions,
        "total_violations":  total_violations,
        "total_students":    total_students,
        "active_sessions":   active_sessions,
        "violation_types":   [dict(r) for r in violation_types],
        "recent_violations": [dict(r) for r in recent_violations],
    }


def log_audit(user_id: int, action: str, details: str = ""):
    """
    Ghi audit log — nhật ký hành động admin.

    Dùng try/except toàn bộ: audit log không quan trọng bằng business logic
    → Nếu ghi log thất bại, không ảnh hưởng đến luồng chính.

    Args:
        user_id: ID admin thực hiện hành động
        action:  mô tả hành động (ví dụ "create_session", "delete_student")
        details: thông tin chi tiết thêm
    """
    try:
        conn = get_db()
        conn.execute(
            "INSERT INTO audit_log (user_id, action, details) VALUES (?, ?, ?)",
            (user_id, action, details)
        )
        conn.commit()
        conn.close()
    except Exception as e:
        logger.debug("Audit log error: %s", e)
