from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, StringConstraints, field_serializer
from sqlalchemy.orm import Session

from ..db import get_session
from ..models.project import Project
from ..services import projects as service

router = APIRouter(prefix="/projects", tags=["projects"])
DatabaseSession = Annotated[Session, Depends(get_session)]


class ProjectCreate(BaseModel):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r"^[^\x00]+$")
    ]


class ProjectArchive(BaseModel):
    archived: bool


class ProjectResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    created_at: datetime
    archived_at: datetime | None

    @field_serializer("id")
    def serialize_id(self, value: int) -> str:
        return str(value)


@router.get("", response_model=list[ProjectResponse])
def list_projects(session: DatabaseSession, archived: bool = False) -> list[Project]:
    return service.list_projects(session, archived=archived)


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(project: ProjectCreate, session: DatabaseSession) -> Project:
    return service.create_project(session, project.name)


@router.patch("/{project_id}", response_model=ProjectResponse)
def archive_project(
    project_id: Annotated[int, Path(ge=1, le=2**63 - 1)],
    change: ProjectArchive,
    session: DatabaseSession,
) -> Project:
    project = service.set_archived(session, project_id, change.archived)
    if project is None:
        raise HTTPException(status_code=404, detail="Проект не найден.")
    return project
