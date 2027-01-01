"""Gemini and Pinecone behind one small interface, so either can be swapped or faked in tests."""
import asyncio
import logging
import math
import time

from .config import Settings

log = logging.getLogger("uvicorn.error")


class Providers:
    def __init__(self, settings: Settings):
        from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
        from pinecone import Pinecone

        if not settings.gemini_api_key or not settings.pinecone_api_key:
            raise RuntimeError("Set GEMINI_API_KEY and PINECONE_API_KEY in backend/.env")
        self.s = settings
        self.llm = ChatGoogleGenerativeAI(model=settings.model, api_key=settings.gemini_api_key)
        self.embeddings = GoogleGenerativeAIEmbeddings(
            model=settings.embedding, api_key=settings.gemini_api_key)
        self.pc = Pinecone(api_key=settings.pinecone_api_key)
        self._index = None

    async def structured(self, schema, system: str, user: str):
        model = self.llm.with_structured_output(schema, method="json_schema")
        started = time.perf_counter()
        result = await model.ainvoke([("system", system), ("human", user)])
        log.info("Gemini %s took %.1fs", schema.__name__, time.perf_counter() - started)
        return result

    async def stream(self, system: str, user: str):
        """Yield the reply piece by piece as Gemini writes it."""
        started = time.perf_counter()
        async for chunk in self.llm.astream([("system", system), ("human", user)]):
            if chunk.text:
                yield str(chunk.text)
        log.info("Gemini reply took %.1fs", time.perf_counter() - started)

    # ---- Pinecone (sync SDK, run in a thread) ----
    def _get_index(self):
        if self._index is None:
            from pinecone import ServerlessSpec

            name = self.s.pinecone_index_name
            if not self.pc.has_index(name):
                # dotproduct is required for dense + sparse vectors in one index
                self.pc.create_index(
                    name=name, dimension=self.s.embedding_dimension, metric="dotproduct",
                    spec=ServerlessSpec(cloud=self.s.pinecone_cloud, region=self.s.pinecone_region))
            info = self.pc.describe_index(name)
            if info.dimension != self.s.embedding_dimension or str(info.metric) not in (
                    "dotproduct", "Metric.DOTPRODUCT"):
                raise RuntimeError(
                    f"Index '{name}' must be {self.s.embedding_dimension}-dim with dotproduct metric")
            self._index = self.pc.Index(name)
        return self._index

    def _dense(self, text: str, task: str) -> list[float]:
        vector = self.embeddings.embed_documents(
            [text], task_type=task, output_dimensionality=self.s.embedding_dimension)[0]
        # gemini-embedding-001 output below 3072 dimensions is not normalised
        norm = math.sqrt(sum(x * x for x in vector)) or 1.0
        return [x / norm for x in vector]

    def _sparse(self, text: str, input_type: str) -> dict:
        item = self.pc.inference.embed(
            model=self.s.sparse_model, inputs=[text],
            parameters={"input_type": input_type, "truncate": "END"})[0]
        return {"indices": list(item["sparse_indices"]), "values": list(item["sparse_values"])}

    def _upsert(self, entry_id: str, text: str, metadata: dict):
        vector = {"id": entry_id, "values": self._dense(text, "RETRIEVAL_DOCUMENT"),
                  "metadata": metadata}
        sparse = self._sparse(text, "passage")
        if sparse["indices"]:
            vector["sparse_values"] = sparse
        self._get_index().upsert(vectors=[vector])

    def _query(self, dense: list[float], sparse: dict, top_k: int, alpha: float = 0.6) -> list[str]:
        kwargs = {}
        if sparse["indices"]:
            kwargs["sparse_vector"] = {"indices": sparse["indices"],
                                       "values": [x * (1 - alpha) for x in sparse["values"]]}
        result = self._get_index().query(vector=[x * alpha for x in dense], top_k=top_k, **kwargs)
        return [m["id"] for m in result["matches"]]

    def _rerank(self, query: str, docs: list[str], top_n: int) -> list[int]:
        result = self.pc.inference.rerank(
            model=self.s.rerank_model, query=query, documents=docs,
            top_n=min(top_n, len(docs)), return_documents=False,
            parameters={"truncate": "END"})
        return [row.index for row in result.data]

    async def upsert(self, entry_id, text, metadata):
        await asyncio.to_thread(self._upsert, entry_id, text, metadata)

    async def search(self, text, top_k=20):
        started = time.perf_counter()
        dense, sparse = await asyncio.gather(
            asyncio.to_thread(self._dense, text, "RETRIEVAL_QUERY"),
            asyncio.to_thread(self._sparse, text, "query"))
        ids = await asyncio.to_thread(self._query, dense, sparse, top_k)
        log.info("Pinecone search took %.1fs", time.perf_counter() - started)
        return ids

    async def rerank(self, query, docs, top_n=5):
        return await asyncio.to_thread(self._rerank, query, docs, top_n)
