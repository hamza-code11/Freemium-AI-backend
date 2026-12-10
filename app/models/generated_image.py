from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, func
from sqlalchemy.orm import relationship
from app.core.database import Base


class GeneratedImage(Base):
    __tablename__ = "generated_images"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    content_id = Column(
        Integer,
        ForeignKey("content_generations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    label = Column(String(100), nullable=False)  # "Thumbnail", "Product Image", etc.
    prompt = Column(Text, nullable=False)  # The prompt used to generate
    url = Column(String(500), nullable=False)  # Relative URL: /uploads/generated/xxx.png
    status = Column(String(20), nullable=False, default="success")  # success / failed
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    content = relationship("ContentGeneration", back_populates="images")
    