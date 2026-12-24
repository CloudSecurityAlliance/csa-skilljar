from .access import register_access_tools
from .assets import register_asset_tools
from .audit import register_audit_tools
from .commerce import register_commerce_tools
from .courses import register_course_tools
from .credentials import register_credential_tools
from .demo import register_demo_tools
from .enrolment import register_enrolment_tools
from .events import register_event_tools
from .feedback import register_feedback_tools
from .groups import register_group_tools
from .lessons import register_lesson_tools
from .paths import register_path_tools
from .progress import register_progress_tools
from .publishing import register_publishing_tools
from .question_banks import register_question_bank_tools
from .questions import register_question_tools
from .quizzes import register_quiz_tools
from .signup_fields import register_signup_field_tools
from .students import register_student_tools
from .taxonomy import register_taxonomy_tools
from .vilt import register_vilt_tools
from .web_packages import register_web_package_tools

__all__ = [
    "register_access_tools",
    "register_asset_tools",
    "register_audit_tools",
    "register_commerce_tools",
    "register_course_tools",
    "register_credential_tools",
    "register_demo_tools",
    "register_enrolment_tools",
    "register_event_tools",
    "register_feedback_tools",
    "register_group_tools",
    "register_lesson_tools",
    "register_path_tools",
    "register_progress_tools",
    "register_publishing_tools",
    "register_question_bank_tools",
    "register_question_tools",
    "register_quiz_tools",
    "register_signup_field_tools",
    "register_student_tools",
    "register_taxonomy_tools",
    "register_vilt_tools",
    "register_web_package_tools",
]
