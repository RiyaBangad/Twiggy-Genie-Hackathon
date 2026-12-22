import os, secrets, hashlib, hmac, time
import jwt
from fastapi import HTTPException
from .db import User,transaction
from sqlalchemy import select
SECRET=os.getenv('JWT_SECRET') or secrets.token_urlsafe(48)
if SECRET=='replace-with-a-long-random-secret':raise RuntimeError('Set JWT_SECRET to a random secret')
def hash_password(password):
    salt=secrets.token_hex(16);digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex();return salt+':'+digest
def verify_password(password,stored):
    try:salt,digest=stored.split(':');return hmac.compare_digest(digest,hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600000).hex())
    except ValueError:return False
def token(uid):return jwt.encode({'sub':uid,'iat':int(time.time()),'exp':int(time.time())+86400},SECRET,algorithm='HS256')
def authenticate(header):
    try:
        scheme,t=header.split(' ',1);assert scheme.lower()=='bearer';uid=jwt.decode(t,SECRET,algorithms=['HS256'],options={'require':['exp','sub']})['sub']
        with transaction(uid) as (_,u):
            if not u:raise ValueError()
        return uid
    except Exception:raise HTTPException(401,'Invalid or expired bearer token')
