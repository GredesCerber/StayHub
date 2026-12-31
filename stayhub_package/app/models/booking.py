from sqlalchemy import Column, Integer, Float, Date, String, ForeignKey
from sqlalchemy.orm import relationship, validates
from app.database import Base


class Booking(Base):
    __tablename__ = "bookings"

    id = Column(Integer, primary_key=True, index=True)
    guest_id = Column(Integer, ForeignKey("guests.id"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.id"), nullable=False)
    check_in_date = Column(Date, nullable=False)
    check_out_date = Column(Date, nullable=False)
    total_cost = Column(Float, nullable=True)
    status = Column(String(20), default="pending")  # pending, confirmed, cancelled, completed (статусы брони)

    guest = relationship("Guest", backref="bookings")
    room = relationship("Room", backref="bookings")

    @validates("total_cost")
    def _round_to_cents(self, _key, value):
        """Хранить сумму до центов, без хвостов вида 0.30000000000000004."""
        return None if value is None else round(value, 2)
