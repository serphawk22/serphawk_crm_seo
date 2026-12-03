"""Facilitator tasks (port of the TS routes/tasks.ts, TasksController):

  GET    /tasks            Paginated<TaskDto> (filters: status, priority, assigneeId, mine, due, meetingId,
                           contactId, companyId, q, sort, cursor, limit)
  GET    /tasks/summary    TaskSummaryDto ("my open follow-ups", caller's timezone)
  GET    /tasks/{id}       TaskDto
  POST   /tasks            201 TaskDto
  PATCH  /tasks/{id}       TaskDto (optimistic version)
  DELETE /tasks/{id}       204 (soft delete)
"""
from fastapi import Depends, Request, Response

from ..context import Principal, current_principal, request_meta
from ..db import get_fac_session
from ..services import tasks as service
from .base import fac_router

router = fac_router()


@router.get("/tasks")
def list_tasks(request: Request, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.list_tasks(session, service.TaskListQuery.parse(request.query_params), p)


@router.get("/tasks/summary")
def task_summary(p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.summary(session, p)


@router.get("/tasks/{task_id}")
def get_task(task_id: str, p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.get_task(session, task_id, p)


@router.post("/tasks", status_code=201)
def create_task(body: service.CreateTaskInput, request: Request, p: Principal = Depends(current_principal),
                session=Depends(get_fac_session)):
    return service.create_task(session, body, p, meta=request_meta(request))


@router.patch("/tasks/{task_id}")
def update_task(task_id: str, body: service.UpdateTaskInput, request: Request,
                p: Principal = Depends(current_principal), session=Depends(get_fac_session)):
    return service.update_task(session, task_id, body, p, meta=request_meta(request))


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: str, request: Request, p: Principal = Depends(current_principal),
                session=Depends(get_fac_session)):
    service.delete_task(session, task_id, p, meta=request_meta(request))
    return Response(status_code=204)
