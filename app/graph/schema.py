"""그래프 스키마: 허용 라벨·관계·방향을 코드로 못 박는다. (Day036 제약 스키마 기반 추출)

  (Vehicle)-[:IS_MODEL]->(Model)-[:MADE_BY]->(Maker)
  (Model)-[:HAS_PART]->(Part)
  (Recall)-[:AFFECTS]->(Model)        리콜 대상 차종 (연식 범위는 Recall 속성)
  (Recall)-[:TARGETS]->(Part)         리콜 대상 부품
  (Vehicle)-[:RECALL_DONE]->(Recall)  정비이력에 남은 리콜 조치 완료 기록

고객·지점 같은 엔티티는 일부러 스키마에 넣지 않는다. 고객은 개인정보라 그래프에 남기지 않고,
지점은 질문 유형에 필요하지 않다. 추출기가 이런 항목을 만들면 검증 층이 버리고 이유를 남긴다.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, field_validator

Label = Literal["Vehicle", "Model", "Maker", "Part", "Recall"]
RelType = Literal["IS_MODEL", "MADE_BY", "HAS_PART", "AFFECTS", "TARGETS", "RECALL_DONE"]

ALLOWED = {
    ("IS_MODEL", "Vehicle", "Model"),
    ("MADE_BY", "Model", "Maker"),
    ("HAS_PART", "Model", "Part"),
    ("AFFECTS", "Recall", "Model"),
    ("TARGETS", "Recall", "Part"),
    ("RECALL_DONE", "Vehicle", "Recall"),
}
KEY_PROP = {"Vehicle": "id", "Recall": "id", "Model": "name", "Maker": "name", "Part": "name"}
LABELS = {"Vehicle", "Model", "Maker", "Part", "Recall"}
REL_TYPES = {r for r, _, _ in ALLOWED}


class Node(BaseModel):
    label: Label
    key: str
    props: dict = {}

    @field_validator("key")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("빈 엔티티 이름")
        return v.strip()


class Edge(BaseModel):
    type: RelType
    src: str          # "Label:key"
    dst: str
    evidence: str     # 근거 청크 id — 벡터 인덱스와 같은 id (공유 ID, Day037)

    def check_direction(self) -> None:
        s, d = self.src.split(":", 1)[0], self.dst.split(":", 1)[0]
        if (self.type, s, d) not in ALLOWED:
            raise ValueError(f"허용되지 않은 관계 방향: ({s})-[:{self.type}]->({d})")
