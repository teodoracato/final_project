from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AnnotationFileRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    column_format: str
    entry_count: int
    invalid_count: int
    uploaded_at: datetime
