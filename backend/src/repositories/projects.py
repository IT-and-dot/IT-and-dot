from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.project import Project


def list_projects(session: Session) -> list[Project]:
    return list(session.scalars(select(Project).order_by(Project.id.desc())))


def add_project(session: Session, name: str) -> Project:
    project = Project(name=name)
    session.add(project)
    return project
