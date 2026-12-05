from sqlalchemy.orm import Session

from ..models.project import Project
from ..repositories import projects as repository


def list_projects(session: Session) -> list[Project]:
    return repository.list_projects(session)


def create_project(session: Session, name: str) -> Project:
    with session.begin():
        return repository.add_project(session, name)
