from pydantic import BaseModel

class Inbound(BaseModel): src: str; dst: str; body: str
class Outbound(BaseModel): src: str; dst: str; body: str
