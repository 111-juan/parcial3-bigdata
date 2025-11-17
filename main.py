# main.py
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, EmailStr
from typing import List
from datetime import datetime
import os

from sqlalchemy import (create_engine, Column, Integer, String, Numeric, DateTime,
                        ForeignKey, func)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker, relationship

# CONFIG: cambia esta URL por la tuya (MySQL)
# ejemplo: mysql+pymysql://usuario:password@localhost:3306/Chinook_AutoIncrement
DATABASE_URL = os.getenv("DATABASE_URL", "mysql+pymysql://admin:admin123@localhost:3306/Chinook_AutoIncrement")

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base = declarative_base()

# --- MODELOS (mapeo a las tablas Chinook) ---
class Track(Base):
    __tablename__ = "Track"
    TrackId = Column(Integer, primary_key=True, index=True)
    Name = Column(String(200), nullable=False)
    AlbumId = Column(Integer)
    MediaTypeId = Column(Integer, nullable=False)
    GenreId = Column(Integer)
    Composer = Column(String(220))
    Milliseconds = Column(Integer, nullable=False)
    Bytes = Column(Integer)
    UnitPrice = Column(Numeric(10,2), nullable=False)

class Customer(Base):
    __tablename__ = "Customer"
    CustomerId = Column(Integer, primary_key=True, index=True)
    FirstName = Column(String(40), nullable=False)
    LastName = Column(String(20), nullable=False)
    Company = Column(String(80))
    Address = Column(String(70))
    City = Column(String(40))
    State = Column(String(40))
    Country = Column(String(40))
    PostalCode = Column(String(10))
    Phone = Column(String(24))
    Fax = Column(String(24))
    Email = Column(String(60), nullable=False)
    SupportRepId = Column(Integer)

class Invoice(Base):
    __tablename__ = "Invoice"
    InvoiceId = Column(Integer, primary_key=True, index=True)
    CustomerId = Column(Integer, ForeignKey("Customer.CustomerId"), nullable=False)
    InvoiceDate = Column(DateTime, nullable=False)
    BillingAddress = Column(String(70))
    BillingCity = Column(String(40))
    BillingState = Column(String(40))
    BillingCountry = Column(String(40))
    BillingPostalCode = Column(String(10))
    Total = Column(Numeric(10,2), nullable=False)

class InvoiceLine(Base):
    __tablename__ = "InvoiceLine"
    InvoiceLineId = Column(Integer, primary_key=True, index=True)
    InvoiceId = Column(Integer, ForeignKey("Invoice.InvoiceId"), nullable=False)
    TrackId = Column(Integer, ForeignKey("Track.TrackId"), nullable=False)
    UnitPrice = Column(Numeric(10,2), nullable=False)
    Quantity = Column(Integer, nullable=False)

# --- Pydantic Schemas ---
class TrackOut(BaseModel):
    TrackId: int
    Name: str
    UnitPrice: float
    class Config:
        orm_mode = True

class CustomerCreate(BaseModel):
    FirstName: str
    LastName: str
    Email: EmailStr
    Address: str | None = None
    City: str | None = None
    Country: str | None = None

class PurchaseItem(BaseModel):
    track_id: int
    quantity: int = 1

class PurchaseRequest(BaseModel):
    customer_id: int
    items: List[PurchaseItem]
    billing_address: str | None = None
    billing_city: str | None = None
    billing_country: str | None = None
    billing_postal_code: str | None = None

class PurchaseResponse(BaseModel):
    invoice_id: int
    total: float

# --- FastAPI app ---
app = FastAPI(title="Tienda de canciones - Chinook (FastAPI)")

# Dependency: get DB session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

from fastapi import Depends

@app.get("/tracks", response_model=List[TrackOut])
def list_tracks(limit: int = 50, offset: int = 0, db=Depends(get_db)):
    tracks = db.query(Track).limit(limit).offset(offset).all()
    return tracks

@app.get("/tracks/{track_id}", response_model=TrackOut)
def get_track(track_id: int, db=Depends(get_db)):
    t = db.query(Track).filter(Track.TrackId == track_id).first()
    if not t:
        raise HTTPException(status_code=404, detail="Track not found")
    return t

@app.post("/customers", status_code=201)
def create_customer(payload: CustomerCreate, db=Depends(get_db)):
    new = Customer(
        FirstName=payload.FirstName,
        LastName=payload.LastName,
        Email=str(payload.Email),
        Address=payload.Address,
        City=payload.City,
        Country=payload.Country
    )
    db.add(new)
    db.commit()
    db.refresh(new)
    return {"customer_id": new.CustomerId}

@app.post("/purchase", response_model=PurchaseResponse)
def purchase(payload: PurchaseRequest, db=Depends(get_db)):
    # 1. Chequear existencia del cliente
    customer = db.query(Customer).filter(Customer.CustomerId == payload.customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail="Customer not found")

    # 2. Validar tracks y calcular total
    total = 0
    items = []
    for it in payload.items:
        track = db.query(Track).filter(Track.TrackId == it.track_id).first()
        if not track:
            raise HTTPException(status_code=404, detail=f"Track {it.track_id} not found")
        line_price = float(track.UnitPrice) * int(it.quantity)
        total += line_price
        items.append((track.TrackId, float(track.UnitPrice), int(it.quantity)))

    # 3. Crear Invoice
    inv = Invoice(
        CustomerId=payload.customer_id,
        InvoiceDate=datetime.utcnow(),
        BillingAddress=payload.billing_address,
        BillingCity=payload.billing_city,
        BillingCountry=payload.billing_country,
        BillingPostalCode=payload.billing_postal_code,
        Total=total
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)

    # 4. Crear InvoiceLine(s)
    for track_id, unit_price, qty in items:
        il = InvoiceLine(
            InvoiceId=inv.InvoiceId,
            TrackId=track_id,
            UnitPrice=unit_price,
            Quantity=qty
        )
        db.add(il)
    db.commit()

    # 5. (Opcional) actualizar total si prefieres calcular desde InvoiceLine
    # recompute_total = db.query(func.sum(InvoiceLine.UnitPrice * InvoiceLine.Quantity)).filter(InvoiceLine.InvoiceId==inv.InvoiceId).scalar()
    # inv.Total = recompute_total or 0
    # db.commit()

    return PurchaseResponse(invoice_id=inv.InvoiceId, total=float(inv.Total))
