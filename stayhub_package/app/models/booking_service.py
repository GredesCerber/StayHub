from sqlalchemy import Column, Integer, Float, ForeignKey
from sqlalchemy.orm import relationship, validates
from app.database import Base


class BookingService(Base):
    __tablename__ = "booking_services"

    id = Column(Integer, primary_key=True, index=True)
    booking_id = Column(Integer, ForeignKey("bookings.id"), nullable=False)
    service_id = Column(Integer, ForeignKey("services.id"), nullable=False)
    quantity = Column(Integer, default=1)
    subtotal = Column(Float, nullable=True)

    booking = relationship("Booking", backref="booking_services")
    service = relationship("Service", backref="booking_services")

    @validates("subtotal")
    def _round_to_cents(self, _key, value):
        """Хранить сумму до центов, без хвостов вида 0.30000000000000004."""
        return None if value is None else round(value, 2)
