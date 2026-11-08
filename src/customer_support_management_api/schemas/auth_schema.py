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

 # 3. Email Verification Request Body
class VerifyEmailRequest(BaseModel):
    email: EmailStr = Field(..., description="Registered email address")
    otp: str = Field(..., min_length=6, max_length=6, description="6-digit verification code")  

# 4. Final User Public Response 
class UserPublicResponse(BaseModel):
    id: str
    email: EmailStr
    name: str
    role: str
    email_verified: bool

class VerifyEmailResponse(BaseModel):
    message: str
    access_token: str
    token_type: str = "bearer"
    user: UserPublicResponse  

# Login Request 
class CustomerLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)


# Token Output
class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"    

