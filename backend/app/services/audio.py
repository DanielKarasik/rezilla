import base64
from typing import Protocol

class TTSProvider(Protocol):
    async def synthesize(self,text:str)->bytes: ...

class MockTTS:
    async def synthesize(self,text:str)->bytes:
        return b''

class HTTPStreamTTS:
    def __init__(self,client,base_url,key): self.client,self.url,self.key=client,base_url,key
    async def synthesize(self,text):
        response=await self.client.post(self.url,headers={'Authorization':'Bearer '+self.key},json={'text':text})
        response.raise_for_status();return response.content
