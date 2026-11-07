from pydantic import BaseModel, EmailStr, Field


# 1. Customer registration payload
class CustomerRegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Rahul Sharma"])
    email: EmailStr = Field(..., examples=["rahul@example.com"])
    password: str = Field(..., min_length=8, max_length=128, examples=["SecurePass@123"])


# 2. Registration response 
class CustomerRegisterResponse(BaseModel):
    message: str
    email: EmailStr