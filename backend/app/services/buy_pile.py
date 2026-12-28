import json, uuid
import aiosqlite

class BuyPile:
    def __init__(self,path): self.path=path
    async def initialize(self):
        async with aiosqlite.connect(self.path) as db:
            await db.execute('CREATE TABLE IF NOT EXISTS buy_pile (id TEXT PRIMARY KEY, snapshot TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)')
            await db.commit()
    async def save(self,snapshot):
        item_id=str(uuid.uuid4())
        async with aiosqlite.connect(self.path) as db:
            await db.execute('INSERT INTO buy_pile(id,snapshot) VALUES (?,?)',(item_id,json.dumps(snapshot)))
            await db.commit()
        return item_id
    async def list(self):
        async with aiosqlite.connect(self.path) as db:
            rows=await (await db.execute('SELECT id,snapshot,created_at FROM buy_pile ORDER BY created_at DESC')).fetchall()
        return [{'id':r[0],'snapshot':json.loads(r[1]),'created_at':r[2]} for r in rows]
