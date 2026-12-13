class StudyAssistantError(Exception):
    """Base class for errors we want to show the student clearly."""


class PdfPasswordError(StudyAssistantError):
    pass


class PdfParseError(StudyAssistantError):
    pass


class NoTextLayerError(StudyAssistantError):
    """Scanned book: no text to extract (OCR is out of scope for the MVP)."""

class EmbeddingError(StudyAssistantError):
    """Ollama unreachable, model missing, or bad response."""

class LLMError(StudyAssistantError):
    """Model call failed: bad key, rate limit, no connection."""