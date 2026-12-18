"""EDINET がダウンロードのたびに付け直す ZIP の日時を復元する。"""

import hashlib
import io
import struct
import zipfile
from datetime import datetime, timedelta


def original_zip(raw: bytes, fetched_at: datetime, digest: str) -> bytes | None:
    """取得当時とバイト単位で一致した ZIP だけを返す。展開・再圧縮はしない。"""
    if hashlib.sha256(raw).hexdigest() == digest:
        return raw
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            # ZIP の各エントリにはローカルヘッダーと中央ディレクトリの両方に日時がある。
            central = archive.start_dir
            offsets = []
            for entry in archive.infolist():
                if raw[central:central + 4] != b"PK\x01\x02":
                    return None
                offsets.extend((entry.header_offset + 10, central + 12))
                central += 46 + sum(struct.unpack_from("<HHH", raw, central + 28))
    except (zipfile.BadZipFile, struct.error):
        return None
    data = bytearray(raw)
    # fetched_at はリクエスト前の端末時刻（UTC または日本時間）。
    # ZIP の日時は日本時間で 2 秒単位。通信と API の待ち時間を 30 秒まで見込む。
    for seconds in range(0, 31, 2):
        for hours in (0, 9):
            dt = fetched_at + timedelta(hours=hours, seconds=seconds)
            time = dt.hour << 11 | dt.minute << 5 | dt.second // 2
            date = (dt.year - 1980) << 9 | dt.month << 5 | dt.day
            for offset in offsets:
                struct.pack_into("<HH", data, offset, time, date)
            if hashlib.sha256(data).hexdigest() == digest:
                return bytes(data)
    return None
