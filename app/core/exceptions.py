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


class VcfFileNotFoundError(DomainError):
    def __init__(self, vcf_id: int) -> None:
        self.vcf_id = vcf_id
        super().__init__(f"VCF file {vcf_id} not found")


class InvalidFileError(DomainError):
    """Raised when an uploaded file has a wrong extension or invalid content."""


class UploadTooLargeError(DomainError):
    def __init__(self, max_bytes: int) -> None:
        self.max_bytes = max_bytes
        super().__init__(f"File is larger than the upload limit of {max_bytes} bytes")


class AnnotationFileNotFoundError(DomainError):
    def __init__(self, annotation_id: int) -> None:
        self.annotation_id = annotation_id
        super().__init__(f"Annotation file {annotation_id} not found")
