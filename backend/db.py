import os, uuid, time
from contextlib import contextmanager
from dotenv import load_dotenv
from sqlalchemy import create_engine, String, Integer, Float, Boolean, JSON, ForeignKey, Text, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session
load_dotenv()
URL=os.getenv('DATABASE_URL','sqlite:///./twiggy.db').replace('postgres://','postgresql+psycopg://').replace('postgresql://','postgresql+psycopg://')
engine=create_engine(URL, pool_pre_ping=True, connect_args={'check_same_thread':False,'timeout':20} if URL.startswith('sqlite') else {})
class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id:Mapped[str]=mapped_column(String(40),primary_key=True,default=lambda:uuid.uuid4().hex)
    email:Mapped[str]=mapped_column(String(254),unique=True)
    password:Mapped[str]=mapped_column(String(300))
    name:Mapped[str]=mapped_column(String(100))
    city:Mapped[str]=mapped_column(String(80))
    address:Mapped[str]=mapped_column(String(300),default='')
    diet:Mapped[str]=mapped_column(String(20),default='veg')
    allergens:Mapped[list]=mapped_column(JSON,default=list)
    budget:Mapped[int]=mapped_column(Integer,default=500)
    constraints:Mapped[dict]=mapped_column(JSON,default=dict)
    revision:Mapped[int]=mapped_column(Integer,default=0)
class Restaurant(Base):
    __tablename__='restaurants'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    name:Mapped[str]=mapped_column(String(160))
    city:Mapped[str]=mapped_column(String(80),index=True)
    cuisine:Mapped[str]=mapped_column(String(80))
    rating:Mapped[float]=mapped_column(Float)
    lat:Mapped[float]=mapped_column(Float)
    lon:Mapped[float]=mapped_column(Float)
    open_hour:Mapped[int]=mapped_column(Integer)
    close_hour:Mapped[int]=mapped_column(Integer)
    description:Mapped[str]=mapped_column(Text)
class Dish(Base):
    __tablename__='dishes'
    id:Mapped[int]=mapped_column(Integer,primary_key=True)
    restaurant_id:Mapped[int]=mapped_column(ForeignKey('restaurants.id'),index=True)
    name:Mapped[str]=mapped_column(String(160))
    category:Mapped[str]=mapped_column(String(20))
    diet:Mapped[str]=mapped_column(String(20))
    jain:Mapped[bool]=mapped_column(Boolean)
    allergens:Mapped[list|None]=mapped_column(JSON,nullable=True)
    spice:Mapped[str]=mapped_column(String(20))
    price:Mapped[int]=mapped_column(Integer)
    prep:Mapped[int]=mapped_column(Integer)
    available:Mapped[bool]=mapped_column(Boolean,default=True)
class Cart(Base):
    __tablename__='cart'
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),primary_key=True)
    dish_id:Mapped[int]=mapped_column(ForeignKey('dishes.id'),primary_key=True)
    quantity:Mapped[int]=mapped_column(Integer)
class Confirmation(Base):
    __tablename__='confirmations'
    id:Mapped[str]=mapped_column(String(80),primary_key=True)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    fingerprint:Mapped[str]=mapped_column(String(64))
    expires:Mapped[float]=mapped_column(Float)
    approved:Mapped[bool]=mapped_column(Boolean,default=False)
    used:Mapped[bool]=mapped_column(Boolean,default=False)
class Order(Base):
    __tablename__='orders'
    id:Mapped[str]=mapped_column(String(40),primary_key=True,default=lambda:uuid.uuid4().hex)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    snapshot:Mapped[dict]=mapped_column(JSON)
    created:Mapped[float]=mapped_column(Float,default=time.time)
    cancelled:Mapped[bool]=mapped_column(Boolean,default=False)
class Message(Base):
    __tablename__='messages'
    id:Mapped[int]=mapped_column(Integer,primary_key=True,autoincrement=True)
    user_id:Mapped[str]=mapped_column(ForeignKey('users.id'),index=True)
    role:Mapped[str]=mapped_column(String(20))
    content:Mapped[str]=mapped_column(Text)
@contextmanager
def transaction(uid=None):
    with Session(engine,expire_on_commit=False) as s:
        try:
            if URL.startswith('sqlite'): s.execute(text('BEGIN IMMEDIATE'))
            u=s.scalar(select(User).where(User.id==uid).with_for_update()) if uid else None
            yield s,u
            s.commit()
        except Exception:
            s.rollback();raise
