import unicodedata


class PlaintextStorageForbidden(Exception):
    """加密房间的正文不能写入 Hub。"""

    def __init__(self, room_id: str):
        self.room_id = room_id
        super().__init__(room_id)

    def safe_display(self) -> str:
        return "".join(
            ch
            if (
                ch.isprintable()
                and unicodedata.category(ch) not in {"Cc", "Cf", "Cs", "Zl", "Zp"}
            )
            else "_"
            for ch in str(self.room_id)[:128]
        )
