class StudyAssistantError(Exception):
    """Base class for errors we want to show the student clearly."""


class PdfPasswordError(StudyAssistantError):
    pass


class PdfParseError(StudyAssistantError):
    pass


class NoTextLayerError(StudyAssistantError):
    """Still no text after OCR, so the scan is too poor to read."""


class OcrError(StudyAssistantError):
    """OCR is not installed or failed."""

class EmbeddingError(StudyAssistantError):
    """Ollama unreachable, model missing, or bad response."""

class LLMError(StudyAssistantError):
    """Model call failed: bad key, rate limit, no connection."""