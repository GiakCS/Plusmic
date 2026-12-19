# Plusmic: come funziona la pipeline

## 1. L'idea in una frase

Un video di 10 ore NON viene elaborato per 10 ore: si costruisce **un ciclo** di playlist
(pochi minuti), lo si normalizza, e lo si **ripete**; il video e un segmento di 60 secondi
ripetuto **senza ricodifica**. Il costo reale e la sola codifica AAC dell'audio finale.

```
tracce ──A──▶ ciclo_raw.flac ──B,C──▶ ciclo_norm.flac ──D──▶ audio.m4a ─┐
                                                                        ├─F─▶ video.mp4
sfondo ──E──▶ segment.mp4 (60s, H.264) ─────────────────────────────────┘
sfondo ──G──▶ thumbnail.jpg          + tracklist.txt, render.json, commands.log
```

## 2. Gli step della pipeline

| Contesto | Comando ffmpeg (semplificato) | Descrizione sintetica con esempio pratico |
|---|---|---|
| A. Ciclo playlist | `-i t1 -i t2 -i t3 -i t1 -filter_complex "[i0][i1]acrossfade=d=6:c1=qsin:c2=qsin[x1];...;atrim=start=6:end=..."` | Unisce le tracce in dissolvenza "equal power" (volume costante). La prima traccia viene ripetuta in coda e poi si taglia: il ciclo finisce esattamente dove ricomincia, quindi il loop non ha stacchi. Es.: 3 tracce da 180s, crossfade 6s → ciclo di 522s. |
| B. Misura loudness | `-af loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json -f null -` | Pass 1: misura loudness integrata (LUFS), true peak e range dinamico senza scrivere file. Es.: input -21.3 LUFS. |
| C. Normalizza | `-af loudnorm=...:measured_I=-21.3:...:linear=true,aresample=48000` | Pass 2: applica un guadagno costante per arrivare a -14 LUFS (il livello a cui YouTube normalizza). `linear=true` evita il "pompaggio" di una compressione dinamica. |
| D. Audio finale | `-stream_loop -1 -i ciclo_norm.flac -af afade=in,afade=out -t 10800 -c:a aac -b:a 256k` | Ripete il ciclo all'infinito, taglia alla durata (`-t` in secondi), applica fade in/out e codifica in AAC una sola volta. E lo step piu lento: ~2 min per ora di video. |
| E. Segmento video | `-loop 1 -i bg.jpg -vf scale,crop -t 60 -c:v libx264 -tune stillimage -crf 18` | Immagine → 60s di H.264 1080p riempiendo il frame (scala e ritaglia, niente bande nere). Con una clip: la rende ripetibile con un `xfade` fine→inizio. |
| F. Mux | `-stream_loop -1 -i segment.mp4 -i audio.m4a -c copy -t 10800 -movflags +faststart` | Ripete il segmento e unisce l'audio con `-c copy`: zero ricodifica, pochi secondi anche per 10 ore. `faststart` sposta l'indice in testa al file (upload e streaming migliori). |
| G. Thumbnail | `-i bg.jpg -frames:v 1 -vf scale=1280:720... thumbnail.jpg` | Frame 1280x720 da usare come base per la miniatura. |

Ogni comando reale, completo, e in `output/<nome>/commands.log`: copialo nel terminale per
sperimentare un singolo step.

## 3. Uso quotidiano

| Contesto | Comando | Descrizione sintetica con esempio pratico |
|---|---|---|
| Nuovo video | `cp projects/example.toml projects/rain-sleep-01.toml` | Un file TOML per video. Modifica `name`, `duration`, `tracks`, `background`. |
| Ordine tracce | rinomina in `01_rain.mp3`, `02_piano.mp3` | Le tracce seguono l'ordine alfabetico; il prefisso numerico viene tolto dal titolo nella tracklist ("01_rainy_cafe" → "Rainy Cafe"). |
| Anteprima veloce | `plusmic render projects/rain-sleep-01.toml --duration 5m` | 5 minuti in poche decine di secondi: controlla audio, crossfade e immagine. |
| Render completo | `plusmic render projects/rain-sleep-01.toml` | Usa la `duration` del TOML. Lascia girare il terminale: vedi `time=` e `speed=` che avanzano. |
| Debug | `plusmic render ... --keep-work` | Conserva i file intermedi in `work/` (ciclo, audio, segmento) per ascoltarli o ispezionarli. |
| Ispezione file | `plusmic probe output/rain-sleep-01/rain-sleep-01.mp4` | Codec, risoluzione, fps, durata, bitrate. Aggiungi `--json` per tutto l'output di ffprobe. |
| Verifica loudness | `ffmpeg -i video.mp4 -af ebur128 -f null - 2>&1 \| tail -12` | Misura indipendente: la riga `I:` deve stare intorno a -14 LUFS. |

### Tempi misurati (4 CPU, sfondo statico 720p)

| Durata video | Tempo render | Dimensione file |
|---|---|---|
| 3 min | ~20 s | 6 MB |
| 1 ora | ~2-3 min (con `aac_coder = "fast"`) | ~120 MB |
| 10 ore | ~25 min stimati | ~1.2 GB |

Il collo di bottiglia e la codifica AAC (step D). `aac_coder = "twoloop"` da qualita
leggermente superiore ma raddoppia il tempo; YouTube ricodifica comunque l'audio.

## 4. Test

| Contesto | Comando | Descrizione sintetica con esempio pratico |
|---|---|---|
| Tutti i test | `pytest` | 29 test in ~10s. |
| Solo logica | `pytest -m "not integration"` | Test unitari: calcolo del ciclo, filtergraph, parsing durate, capitoli. Non eseguono ffmpeg: istantanei. |
| Solo end-to-end | `pytest -m integration` | Crea asset demo, renderizza 60s e verifica: H.264 + AAC, risoluzione, durata ±0.5s, loudness ±1 LU, file di supporto, dry-run. |
| Un test | `pytest tests/test_units.py::test_plan_cycle_math -v` | Utile mentre modifichi una funzione. `-v` mostra il nome di ogni test. |
| CI | `.github/workflows/tests.yml` | GitHub Actions esegue `pytest` a ogni push e pull request su Ubuntu con ffmpeg: la PR mostra la spunta verde/rossa. |

## 5. Git: branch, commit, pull request

| Contesto | Comando | Descrizione sintetica con esempio pratico |
|---|---|---|
| Nuovo lavoro | `git checkout -b feature/shuffle-per-ciclo` | Crea un branch: `main` resta stabile, il lavoro si isola. |
| Cosa e cambiato | `git status` / `git diff` | File modificati e righe cambiate prima di committare. |
| Preparare | `git add src/ tests/` | Mette in "stage" solo cio che vuoi nel commit. `output/` e gli audio sono esclusi da `.gitignore`. |
| Commit | `git commit -m "Aggiunge shuffle diverso per ogni ciclo"` | Fotografia del codice con un messaggio che spiega il perche. |
| Pubblicare | `git push -u origin feature/shuffle-per-ciclo` | Invia il branch su GitHub; `-u` collega il branch locale a quello remoto. |
| Revisione | Apri la Pull Request su GitHub | Confronti il branch con `main`, la CI esegue i test, poi fai merge. |
| Aggiornarsi | `git checkout main && git pull` | Scarica il `main` aggiornato dopo il merge. |

## 6. Struttura del codice

| File | Responsabilita |
|---|---|
| `src/plusmic/cli.py` | Comandi `render`, `demo`, `probe` (argparse). |
| `src/plusmic/config.py` | Lettura TOML (`tomllib`, libreria standard), durate (`2h30m`), risoluzioni (`4k`). |
| `src/plusmic/audio.py` | Step A-D: timeline del ciclo, crossfade, loudnorm 2 passate, loop + AAC. |
| `src/plusmic/video.py` | Step E, G: segmento da immagine o clip seamless, thumbnail. |
| `src/plusmic/render.py` | Orchestrazione, mux (F), tracklist, `render.json`. |
| `src/plusmic/ffmpeg.py` | Esecuzione e log dei comandi, ffprobe, parsing JSON di loudnorm. |
| `src/plusmic/demo.py` | Asset sintetici (accordi + rumore rosa, gradiente) per provare tutto senza musica. |

Nessuna dipendenza Python esterna a runtime: tutto il lavoro pesante lo fa ffmpeg.

## 7. Problemi comuni

| Sintomo | Causa e soluzione |
|---|---|
| `Mancano ffmpeg, ffprobe` | ffmpeg non installato o non nel PATH. Vedi tabella "Avvio rapido" nel README. |
| `Tracce troppo corte per un crossfade` | Ogni traccia deve durare piu del doppio del crossfade. Riduci `crossfade`. |
| `Nessuna traccia audio trovata` | Il glob in `tracks` e relativo al file TOML: controlla `../assets/audio/*.mp3`. |
| Bande nere / immagine tagliata | Lo sfondo viene ritagliato per riempire il 16:9: usa immagini 16:9 (1920x1080 o 3840x2160). |
| Clip con scatto al loop | Aumenta `clip_crossfade` (es. 2.0) o usa una clip gia pensata per il loop. |
