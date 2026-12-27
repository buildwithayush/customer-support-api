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

# ==========================================
# AGENT INVITE & ONBOARDING SCHEMAS
# ==========================================

class AgentInviteRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Ayush Umrao"])
    email: EmailStr = Field(..., examples=["ayush.agent@supportdesk.local"])


class AgentAcceptInviteRequest(BaseModel):
    email: EmailStr = Field(..., examples=["ayushq.agent@supportdesk.local"])
    otp: str = Field(..., min_length=6, max_length=6, examples=["482910"])
    password: str = Field(..., min_length=8, max_length=128, examples=["AgentPass@123"])


class AgentStatusResponse(BaseModel):
    id: str
    name: str
    email: EmailStr
    role: str
    is_active: bool
    released_tickets_count: int = 0
    message: str


# ==========================================
# FORGOT & RESET PASSWORD SCHEMAS
# ==========================================

class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., examples=["rahul@example.com"])


class ResetPasswordRequest(BaseModel):
    email: EmailStr = Field(..., examples=["rahul@example.com"])
    otp: str = Field(..., min_length=6, max_length=6, examples=["918273"])
    new_password: str = Field(..., min_length=8, max_length=128, examples=["NewStrongPass@123"])


class GenericMessageResponse(BaseModel):
    message: str

class DeleteAccountConfirmRequest(BaseModel):
    otp: str = Field(..., min_length=6, max_length=6)


class DeleteAccountResponse(BaseModel):
    message: str    
