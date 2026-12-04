import json
from typing import Any, Dict, Optional

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

import database.engine as db_engine
from database.models import FSMStateRecord


class SQLiteFSMStorage(BaseStorage):
    """Персистентное хранилище FSM-состояний и данных в SQLite через SQLAlchemy."""

    @staticmethod
    def _serialize_key(key: StorageKey) -> str:
        return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.thread_id or ''}:{key.business_connection_id or ''}:{key.destiny}"

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        raw_key = self._serialize_key(key)
        state_str = state.state if isinstance(state, State) else state
        async with db_engine.async_session() as session:
            rec = await session.get(FSMStateRecord, raw_key)
            if rec is None:
                rec = FSMStateRecord(key=raw_key, state=state_str, data_json="{}")
                session.add(rec)
            else:
                rec.state = state_str
            await session.commit()

    async def get_state(self, key: StorageKey) -> Optional[str]:
        raw_key = self._serialize_key(key)
        async with db_engine.async_session() as session:
            rec = await session.get(FSMStateRecord, raw_key)
            return rec.state if rec else None

    async def set_data(self, key: StorageKey, data: Dict[str, Any]) -> None:
        raw_key = self._serialize_key(key)
        payload = json.dumps(data or {}, ensure_ascii=False)
        async with db_engine.async_session() as session:
            rec = await session.get(FSMStateRecord, raw_key)
            if rec is None:
                rec = FSMStateRecord(key=raw_key, state=None, data_json=payload)
                session.add(rec)
            else:
                rec.data_json = payload
            await session.commit()

    async def get_data(self, key: StorageKey) -> Dict[str, Any]:
        raw_key = self._serialize_key(key)
        async with db_engine.async_session() as session:
            rec = await session.get(FSMStateRecord, raw_key)
            if not rec or not rec.data_json:
                return {}
            try:
                parsed = json.loads(rec.data_json)
                return parsed if isinstance(parsed, dict) else {}
            except json.JSONDecodeError:
                return {}

    async def close(self) -> None:
        return None
