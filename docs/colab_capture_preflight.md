# Private Drive capture preflight

Run in an authenticated Google Colab notebook. No public sharing, tokens in source, or order routing. Use the research branch, not main.

```python
from google.colab import drive
drive.mount('/content/drive')
```

```bash
!git clone --branch feature/win-wdo-trustworthy-ingestion --single-branch https://github.com/dejairps85-afk/ai-trading-agent.git /content/ai-trading-agent
%cd /content/ai-trading-agent
!python -m futures_lab.umdf_archive_inventory "/content/drive/MyDrive/Ai-trading"
```

If the folder is not at this path, inspect the mounted Drive and use the actual folder path. If cloning requires authentication, use an authorized private repository checkout without embedding credentials in notebook cells.

The inventory reads ZIP directories and PCAP headers only. It does not validate full CRC, decode market events, or approve training. Keep captures private. Before decoding, establish channel/source/destination/port and matching template version from the actual capture and official specification. Validate sequence continuity, instrument identity, event dates and trade fields. Do not combine snapshots and incrementals unless their session/channel alignment is established. Never infer WDO coverage from WIN files. No real orders.
