class DomainError(Exception):
    """Base class for errors raised by the business logic layer."""


class ProjectNotFoundError(DomainError):
    def __init__(self, project_id: int) -> None:
        self.project_id = project_id
        super().__init__(f"Project {project_id} not found")


class ProjectNameTakenError(DomainError):
    def __init__(self, name: str) -> None:
        self.name = name
        super().__init__(f"A project named {name!r} already exists")
