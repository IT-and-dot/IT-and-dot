from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..models.project import Project


def list_projects(session: Session, *, archived: bool = False) -> list[Project]:
    condition = Project.archived_at.is_not(None) if archived else Project.archived_at.is_(None)
    return list(session.scalars(select(Project).where(condition).order_by(Project.id.desc())))


def add_project(session: Session, name: str) -> Project:
    project = Project(name=name)
    session.add(project)
    return project


def set_archived(session: Session, project_id: int, archived: bool) -> Project | None:
    archived_at = func.coalesce(Project.archived_at, func.now()) if archived else None
    statement = update(Project).where(Project.id == project_id).values(archived_at=archived_at)
    return session.scalars(statement.returning(Project)).one_or_none()
