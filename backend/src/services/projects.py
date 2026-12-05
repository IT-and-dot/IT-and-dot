from sqlalchemy.orm import Session

from ..models.project import Project
from ..repositories import projects as repository


def list_projects(session: Session, *, archived: bool = False) -> list[Project]:
    return repository.list_projects(session, archived=archived)


def create_project(session: Session, name: str) -> Project:
    with session.begin():
        return repository.add_project(session, name)


def set_archived(session: Session, project_id: int, archived: bool) -> Project | None:
    with session.begin():
        return repository.set_archived(session, project_id, archived)
