from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class AnnotationFile(Base):
    __tablename__ = "annotation_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)
    column_format: Mapped[str] = mapped_column(String(20))
    entry_count: Mapped[int] = mapped_column()
    invalid_count: Mapped[int] = mapped_column()
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Annotation(Base):
    """A variant matched to a row of an annotation file (one row per variant and file)."""

    __tablename__ = "annotations"
    # The same variant may be annotated by several files, but only once per file.
    # The unique index starts with variant_id, so it also serves lookups by variant.
    __table_args__ = (
        UniqueConstraint("variant_id", "annotation_file_id", name="uq_annotations_variant_file"),
    )

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True)
    variant_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        ForeignKey("variants.id", ondelete="CASCADE"),
    )
    annotation_file_id: Mapped[int] = mapped_column(
        ForeignKey("annotation_files.id", ondelete="CASCADE"), index=True
    )
    gene: Mapped[str | None] = mapped_column(String, index=True)
    clinical_significance: Mapped[str | None] = mapped_column(String, index=True)
