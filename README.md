# Plusmic

Pipeline in Python per produrre video YouTube lunghi (2-10 ore) di musica strumentale
a tema (studio, lavoro, sonno). Prende tracce audio e uno sfondo (immagine o clip in loop)
e genera un MP4 pronto per l'upload, con crossfade, loudness normalizzata e tracklist.

Guida completa, passo per passo: [docs/PIPELINE.md](docs/PIPELINE.md).

## Avvio rapido

| Contesto | Comando | Descrizione sintetica con esempio pratico |
|---|---|---|
| Prerequisito | `ffmpeg -version` | Verifica che ffmpeg sia installato. Se manca: `brew install ffmpeg` (macOS), `sudo apt install ffmpeg` (Ubuntu), `winget install Gyan.FFmpeg` (Windows). |
| Ambiente isolato | `python3 -m venv .venv` poi `source .venv/bin/activate` | Crea un ambiente Python separato per il progetto (su Windows: `.venv\Scripts\activate`). |
| Installazione | `pip install -e ".[dev]"` | Installa `plusmic` in modalita "editable" (le modifiche al codice valgono subito) + pytest. |
| Prova senza musica | `plusmic demo` poi `plusmic render demo/demo.toml` | Genera 3 tracce sintetiche e uno sfondo, poi renderizza un video di 3 minuti in `demo/output/`. |
| Video vero | `plusmic render projects/example.toml` | Metti le tracce in `assets/audio/` e lo sfondo in `assets/images/`, poi lancia il render. |
| Prova veloce | `plusmic render projects/example.toml --duration 10m` | Stesso progetto ma solo 10 minuti: controlli il risultato prima del render di ore. |
| Vedere i comandi | `plusmic render projects/example.toml --dry-run` | Stampa i comandi ffmpeg senza eseguirli. Li trovi anche in `output/<nome>/commands.log`. |
| Test | `pytest` | 29 test: logica pura + render reale di 60s con verifica di codec, durata e loudness. |

## Cosa produce

```
output/lofi-study-01/
├── lofi-study-01.mp4   # video finale H.264 + AAC, faststart
├── tracklist.txt       # capitoli per la descrizione YouTube (0:00 Titolo)
├── thumbnail.jpg       # base 1280x720 per la miniatura
├── render.json         # manifest: tracce, loudness misurata, output (usato dalla skill metadati)
└── commands.log        # ogni comando ffmpeg eseguito, rilanciabile a mano
```

## Diritti sulla musica

Usa solo musica di cui hai i diritti per uso commerciale su YouTube (composta da te,
generata con un servizio che concede la licenza commerciale, o royalty-free con licenza
YouTube esplicita). Altrimenti Content ID blocca la monetizzazione.
