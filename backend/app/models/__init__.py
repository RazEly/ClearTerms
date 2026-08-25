"""Database models.

ORM entities only. Not the API surface — wire format lives in app.schemas.

All entities are re-exported here so importing app.models registers every
table on Base.metadata (needed by Alembic and test-schema creation).
"""

from app.models.analysis import Analysis
from app.models.attachment import Attachment
from app.models.base import Base
from app.models.conversation import Conversation
from app.models.document import Document
from app.models.finding import Finding
from app.models.forum import Comment, CommentVote, Post, PostVote
from app.models.history import HistoryEntry
from app.models.message import Message
from app.models.notification import Notification
from app.models.preference import Preference
from app.models.rate_limit import RateLimit
from app.models.user import User

__all__ = [
    "Analysis",
    "Attachment",
    "Base",
    "Comment",
    "CommentVote",
    "Conversation",
    "Document",
    "Finding",
    "HistoryEntry",
    "Message",
    "Notification",
    "Post",
    "PostVote",
    "Preference",
    "RateLimit",
    "User",
]
