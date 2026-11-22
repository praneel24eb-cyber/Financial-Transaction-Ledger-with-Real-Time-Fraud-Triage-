"""Demonstration roles only: callers choose roles; this is not authentication."""
from fastapi import Request, HTTPException, Depends

ROLES = {"customer", "analyst", "admin"}

def get_current_role(request: Request) -> str:
    role = request.headers.get("X-User-Role") or request.cookies.get("user_role", "customer")
    role = role.lower()
    if role not in ROLES:
        raise HTTPException(400, "Unknown demonstration role.")
    return role

class RoleChecker:
    def __init__(self, allowed_roles):
        self.allowed_roles = set(allowed_roles)

    def __call__(self, role: str = Depends(get_current_role)):
        if role not in self.allowed_roles:
            raise HTTPException(403, "Access denied for this demonstration role.")
        return role

require_analyst_or_admin = RoleChecker(["analyst", "admin"])
require_admin = RoleChecker(["admin"])