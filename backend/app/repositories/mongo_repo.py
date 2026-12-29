from copy import deepcopy
import pymongo
from backend.app.config import settings

class MongoRepository:
    def __init__(self):
        self._client=None
        self._memory_evidence={}
        self._memory_events={}

    @property
    def client(self):
        if self._client is None:
            self._client=pymongo.MongoClient(settings.MONGO_URI,serverSelectionTimeoutMS=1000,
                connectTimeoutMS=1000,socketTimeoutMS=1000)
        return self._client

    def _write(self,collection,key,document):
        doc=deepcopy(document)
        doc["_id"]=key
        if settings.AUXILIARY_MODE == "memory":
            store=self._memory_evidence if collection == "fraud_evidence" else self._memory_events
            store[key]=doc
        else:
            # Exceptions propagate: the outbox must not acknowledge failed durable writes.
            self.client[settings.MONGO_DB_NAME][collection].replace_one({"_id":key},doc,upsert=True)

    def upsert_alert_evidence(self,alert_id,evidence_doc):
        self._write("fraud_evidence",int(alert_id),{**evidence_doc,"alert_id":alert_id})
    def upsert_fraud_evidence(self,txn_id,evidence_doc):
        self._write("fraud_evidence",f"txn_{txn_id}",{**evidence_doc,"txn_id":txn_id})
    def insert_raw_event(self,event_id,event_doc):
        self._write("raw_events",f"event_{event_id}",event_doc)

    def _read(self,key):
        if settings.AUXILIARY_MODE == "memory":
            return deepcopy(self._memory_evidence.get(key))
        return self.client[settings.MONGO_DB_NAME]["fraud_evidence"].find_one({"_id":key})
    def get_alert_evidence(self,alert_id):
        return self._read(int(alert_id))
    def get_fraud_evidence(self,txn_id):
        return self._read(f"txn_{txn_id}")
    def ping(self):
        return bool(self.client.admin.command("ping"))

mongo_repo=MongoRepository()