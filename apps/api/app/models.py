"""Database tables.

Changes from the v1 SQLite schema:
- `import_batches` replaces `import_logs`: one row per upload (v1 wrote one row per
  company with whole-file counts), and every activity record points to the batch it
  came from, so each number can be traced back to its source file.
- `activity_rules` moves from CSV into the database next to `emission_factors`.
- Surrogate integer keys everywhere; v1's `factor_id` becomes `factor_code`.
- Reduction targets are not migrated yet (out of scope for phase 1).
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    source_rows: Mapped[int] = mapped_column(Integer)
    imported_rows: Mapped[int] = mapped_column(Integer)
    invalid_rows: Mapped[int] = mapped_column(Integer)
    duplicate_rows: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ActivityRecord(Base):
    __tablename__ = "activity_records"
    __table_args__ = (
        UniqueConstraint("company_id", "record_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(String(100))
    activity_date: Mapped[date] = mapped_column(Date, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    activity_type: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    company: Mapped[Company] = relationship()
    site: Mapped[Site] = relationship()
    department: Mapped[Department] = relationship()


class ActivityRule(Base):
    __tablename__ = "activity_rules"

    activity_type: Mapped[str] = mapped_column(String(100), primary_key=True)
    scope: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(100))
    default_unit: Mapped[str] = mapped_column(String(20))


class EmissionFactor(Base):
    __tablename__ = "emission_factors"
    __table_args__ = (
        # Same rule v1 enforced in code: one factor per (type, unit, year), so emissions can't double count.
        UniqueConstraint("activity_type", "unit", "valid_year"),
        CheckConstraint("factor_value > 0", name="factor_value_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    factor_code: Mapped[str] = mapped_column(String(50), unique=True)
    activity_type: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(20))
    factor_value: Mapped[float] = mapped_column(Float)
    factor_unit: Mapped[str] = mapped_column(String(50))
    valid_year: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(500))
    version: Mapped[str] = mapped_column(String(50))
