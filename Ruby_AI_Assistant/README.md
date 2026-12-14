# Ruby AI Assistant

Vanakkam Rubash! Ithu unga **24/7 personal + financial automation assistant**. Cost **Rs. 0** - ellame free tier + local AI.

---

## 1. Start panna oru click

| File | Enna pannum |
|---|---|
| `Ruby_AI_Talk.bat` | **Mic ON-a ready-a open pannum** - double click panni pesunga. Ruby kelkkum, unga voice-la bathil sollum |
| `Ruby_AI_VoiceDemo.bat` | Clone voice-a 3 sample pesi kaattum (voice correct-a nu check panna) |
| `Ruby_AI_MicTest.bat` | Voice output + mic input rendum check pannum (enna problem nu exact-a sollum) |
| `Ruby_AI_Start.bat` | Voice/Text console open pannum (type pannalam, illa `voice on` sonna pesalam) |
| `Ruby_AI_24x7_Watchdog.bat` | Daemon start pannum + crash aana automatic-a restart pannum (never stops) |
| `Ruby_AI_Ollama_Setup.bat` | Offline model (`qwen2.5:1.5b`) download panni Ollama-ready pannum |
| `Ruby_AI_Install_Autostart.bat` | Windows login-la automatic-a start aaga try pannum (admin venum; illa na Startup shortcut already set) |

Daemon already **Startup folder-la auto-start** aaga set pannirukken (`Ruby AI 24x7` shortcut).
Nirkka venum na: `taskkill /IM python.exe /F` illa Task Manager-la `python` end pannunga.

---

## 2. Keys podunga (5 nimisham)

`F:\Rubash Projects\Ruby_AI_Assistant\.env` file open panni ithu podunga:

```
GEMINI_API_KEY=unga_free_gemini_key
OPENROUTER_API_KEY=unga_free_openrouter_key
```

- Gemini free key: <https://aistudio.google.com/app/apikey>
- OpenRouter free key: <https://openrouter.ai/keys>

Keys illaamalum Ruby AI odum - last option-a "setup instructions" sollum. Keys poduna full brain work aagum.

---

## 3. Auto-Fallback Engine (never stop working)

`ruby_ai_engine.py` la 4 tier (2026-12-14 update - quota handling full-a automatic):

1. **Google Gemini Flash** (`gemini-flash-latest`)
2. Rate limit / quota error aana udane **Gemini Flash Lite** (`gemini-flash-lite-latest`) - idhukku **thani free quota** irukku
3. Google full-a mudinja **OpenRouter free models** (`gemini-2.0-flash-exp:free`, `llama-3.3-70b-instruct:free`, ...)
4. Internet illa na **Local Ollama** (`http://localhost:11434`) - 100% offline, unlimited, free (server off-a irundha **automatic-a start aagum**)

### Quota automatic-a handle aagudhu eppadi

- **429 / quota error** vandha andha model **0.5 second-la** fail aagi (munnadi 10 second kathirundhom - SDK retry),
  udane adhutha model-ku switch aagum.
- Google error-la sonna **exact retry time** (e.g. `retry in 6h33m`) parse panni,
  adhu varaikkum andha model-a **skip** pannum. Fixed 15 min-ku appuram thirumba try pannaadhu.
- Cooldown state **`logs/ai_cooldowns.json`**-la save aagum. Ruby AI restart aanaalum
  quota mudinjha model-a thirumba try panni neram waste pannaadhu.
- **Pala Gemini keys** podalam - oru key quota mudinja adhutha key automatic-a use aagum:
  ```env
  GEMINI_API_KEY=key1,key2,key3
  ```
  (illa `GEMINI_API_KEY_2=...`, `GEMINI_API_KEY_3=...` nu thani lines)
- `status` command (illa `python ruby_ai_engine.py`) - endha provider READY,
  endha provider evvalavu neram cooldown-la nu kaattum.

Test panna:

```bat
python ruby_ai_engine.py
```

### 0-token commands (AI quota selavu aagaadhu)

Ithu ellam **local-a** answer aagum - API call illa, internet illa, token illa:

| Type pannunga | Enna varum |
|---|---|
| `time enna` / `enna neram` | Ippo time + date |
| `date` / `thethi enna` | Innaiku date |
| `vanakkam` / `hi` / `nandri` | Local reply |
| `battery` | Battery % + charging state |
| `pc status` / `ram` / `disk` | CPU, RAM, disk free |
| `market open ah` | NSE market open/closed (local clock) |
| `paper bot status` / `bot status` | Paper bot positions + trades (local JSON) |

Veru real questions mattum AI-ku pogum - adhanaala quota romba neram varaikkum pogum.

### Ollama install (unlimited offline backup)

Unga PC-la **Ollama install aagiduchu** (v0.40.22, `http://localhost:11434` la auto start aagum).

| Enna | Details |
|---|---|
| Model | **`qwen2.5:1.5b`** (~986 MB) - chinna, fast, reliable |
| Model folder | **`F:\ollama-models`** (C: drive full aagudhala F: ku maathinom) |
| Speed (unga PC) | ~2.6-4.8s oru short reply (warm), ~13 tok/s |
| Setting | `OLLAMA_MODELS=F:\ollama-models` (user environment variable) |

> `llama3.2` (2 GB) uninstall panniduchu - adhu ee Ollama version-la `@@@@@` loop aagi velai seiyaadhu.
> `qwen2.5:1.5b` English-la nalla velai seiyum; Tanglish-la weak (kadaisi backup mattum).

Model venum na: `Ruby_AI_Ollama_Setup.bat` double click pannunga.

Ollama already installed path: `%LOCALAPPDATA%\Programs\Ollama\ollama.exe`



---

## 4. Skills

### Skill 1 - File Organizer
Downloads/Documents-la kulla files-ah category-wise (Images, Documents, Financial, Code, ...) sort pannum.
**First plan mattum kaattum.** Neenga `YES` sonna appuram mattum real-a move pannum.

```
organize downloads
```

### Skill 2 - Financial summary (CSV / Excel)
Expense sheet-um trading log-um auto detect pannum.

```
finance samples/expenses_sample.csv
finance F:\Rubash Projects\zerodha_algo_bot\paper_trades_log.csv
```

Kudukkum: total P&L, win rate, best/worst trade, top symbols (illa) total spend, top categories.

---

## 4b. Unga Voice-la pesa (voice clone - free & offline)

Ruby AI unga kural-la dhaan pesum. Ithu **Pocket TTS** (Kyutai) - 100% free, offline, CPU-la odum.

**Step 1:** `Ruby_AI_Record_Voice.bat` double click pannunga
**Step 2:** Screen-la varum 5 lines padikkunga (~20 second)
**Step 3:** `Ruby_AI_Start.bat` run pannunga - ippo Ruby AI unga voice-la pesum

Test panna: `python ruby_voice.py --test`

### Ruby-oda pesa eppadi (mic mode)

**Easy way:** `Ruby_AI_Talk.bat` double click pannunga -> mic already ON.
Screen-la "(Kelkiren... pesunga)" nu vandha udane pesunga.

**Normal way:** `Ruby_AI_Start.bat` -> `voice on` type pannunga.

- First time model load **30-65 second** aagum (CPU). Adhukku appuram fast.
- Pesum munnaadi konjam neram wait pannunga, appuram clear-a pesunga.
- Kekkalana `voice off` panni type pannalum Ruby work aagum.
- Google speech-to-text use aagudhu, so **internet venum** (mic-ku illa).

### Noise cleanup (crystal clear voice)
Unga recording-la irukkura fan/AC sound, hiss, rumble ellam automatic-a clean aagum
(`voice_clean.py` - spectral gating + band-pass + declick + normalize).

| Measure | Unga PC-la result |
|---|---|
| Noise floor | 0.00701 -> **0.00081** (8.7x kammi) |
| Speech volume | 0.0142 -> **0.1353** (9.5x loud) |
| Output SNR | **~62 dB** (crystal clear) |

Pudhusa record pannina `Ruby_AI_Record_Voice.bat` thaana clean pannum.
Manual-a rebuild panna: **`Ruby_AI_Rebuild_Voice.bat`**

- Voice sample: `voice_samples\my_voice.wav`
- Cleaned sample: `voice_samples\my_voice_clean.wav`
- Fast cache: `voice_samples\my_voice.safetensors`
- Tamil + Tanglish support: multilingual model use aagum (`models\pocket-multilingual`)
- Measured speed (unga PC): model load ~6-20s, oru sentence speech ~5-6s
- Vendaam na `.env` la `RUBY_VOICE=windows` podunga (default Windows voice varum)

> Ithu unga sondha kural-ku mattum. Vera yaaru voice-ah clone pannadheenga - adhu illegal & model license-la prohibited.

---

## 5. Daemon-a command anuppa (hands-free)

`inbox` folder-la `.txt` file podunga:

```
inbox\rubash_task.txt     ->   finance C:\Users\Rubash\Downloads\expenses.csv
```

Ruby AI automatic-a execute panni:
- result: `outbox\<time>_rubash_task.md`
- original command: `inbox\done\` ku move aagum
- alive proof: `heartbeat.json`

---

## 6. MCP servers (OpenCode-la already connected)

Ithu ellam **pure Python**, Node.js thevai illa:

| MCP | Tools |
|---|---|
| `ruby-filesystem` | list / read / search / info / write (workspace mattum) / organize / delete (YES confirm compulsory) |
| `ruby-browser` | open / goto / read / click / fill / press / links / screenshot / scroll / close |
| `ruby-skills` | organize_files / financial_summary / list_data_files |

Check panna: `opencode mcp list`

Filesystem restrictions: `Ruby_AI_Assistant`, `Downloads`, `Documents`, `Desktop` mattum. Extra folder venum na `.env` la:
`SAFE_FOLDERS=D:\Trading;E:\Office`

---

## 7. Safety rules (AGENTS.md la strict-a ezhuthirukken)

Ruby AI **YES/NO kekkamal** ithu edhuvum pannaadhu:

- Money transaction / broker order
- File delete / overwrite
- External message (email, Telegram, WhatsApp)

`delete_file` tool kooda `confirm=True` illa na automatic-a abort aagum.

---

## 8. Folder structure

```
Ruby_AI_Assistant\
|-- .env                      # API keys (git-la pogadhu)
|-- .gitignore
|-- AGENTS.md                 # strict safety rules
|-- Ruby_AI_Start.bat         # console launcher
|-- Ruby_AI_24x7_Watchdog.bat # auto-restart daemon
|-- Ruby_AI_Install_Autostart.bat
|-- ruby_ai_engine.py         # 4-tier auto-fallback brain
|-- ruby_assistant.py         # voice + text assistant
|-- ruby_skills.py            # Skill 1 + Skill 2
|-- ruby_daemon.py            # 24/7 inbox watcher
|-- ruby_mcp_core.py          # mini MCP framework (no Node)
|-- mcp_filesystem_server.py
|-- mcp_browser_server.py
|-- mcp_skills_server.py
|-- requirements.txt
|-- samples\expenses_sample.csv
\-- inbox\ outbox\ logs\ screenshots\
```

---

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| "Ollama not running" | Ollama install pannunga + `ollama run qwen2.5:1.5b` |
| Voice kekkala | Mic permission check pannunga; `voice off` panni type pannalam |
| Gemini 429 error | Automatic-a Lite/OpenRouter fallback aagum, onnum panna vendaam |
| Daemon odalaiya? | `heartbeat.json` time paakunga; `Ruby_AI_24x7_Watchdog.bat` run pannunga |
| Voice naduvula silence / unwanted sound | Inimey varadhu: `ruby_voice.py` EOS-ku appuram silence-ah trim pannum + `voice_clean.py` gate/compress pannum. Audio `logs\ruby_speech.wav`-la check pannalam. |
| Voice build fail ("file locked") | `Ruby_AI_Rebuild_Voice.bat` use pannunga - daemon-ah auto stop/start pannum |
| Console-la INFO/WARNING spam | Fix aachu - root log level WARNING, pocket_tts noise varadhu |
| Robot voice varudhu (clone illa) | Console-la `[VOICE] Cloned voice fail -> ...` line paakunga. Reason `logs\ruby_voice_debug.log`-la irukkum. `Ruby_AI_VoiceDemo.bat` run panni confirm pannunga |
| Tamil word letter-letter-a padikkudhu | Fix aachu - `tamil_text.py` Tanglish-ah Tamil script-ku maathi model-ku anuppum (`RUBY_TTS_SCRIPT=auto`) |
| Speech romba fast (2-3 second) | Fix aachu - short audio-ah auto retry pannum + `RUBY_TTS_SPEED=1.15` (15% slow) |
| Mic-la onnum kekkala | `mic test` -> `mic devices` -> `mic auto` (best mic kandupidikkum) |

---

## 10. Voice pipeline eppadi work aagudhu (2026-12-13 fix)

```
AI reply
   |
   v  tamil_text.normalize_for_speech()
[1] Markdown / URL / file path / emoji remove
[2] Short form -> spoken form      (AI->ஏஐ, Rs->ரூபாய், %->சதவீதம், P&L->லாபம் நஷ்டம்)
[3] Numbers -> Tamil words          (10,000 -> பத்தாயிரம், 1,289.66 -> ... புள்ளி ...)
[4] Tanglish -> Tamil script        (vanakkam -> வணக்கம்) so model natural-a pesum
   |
   v  tamil_text.tts_chunks()   (word boundary-la mattum split - mid-word cut illa)
   |
   v  ruby_voice._generate_chunk()  (audio short-a vandha -> 3 time varai retry)
   |
   v  fade edges + 120/220ms natural pause + _cap_length + _slow_down(1.15)
   |
   v  _write_wav() -> winsound play
```

**Root causes (enna aachu):**
1. **Robot voice** - cloned voice generation fail aana appo `speak()` silent-a Windows SAPI-ku poiduchu.
   Ippo reason console-la + log-la loud-a varum.
2. **Letter-by-letter Tamil** - raw Latin Tanglish direct-a TTS-ku poi English phonetics-la padichudhu.
   Ippo Tamil script-ku convert pannrom (code-mixing model-ku adhu natural).
3. **2-3 second rushed speech** - model EOS-ah early-a solli sentence-ah vettidum (same sentence 10.6s / 3.2s / 4.6s nu maarum).
   Ippo expected duration-ku kammi-na auto retry + 15% slow.
4. **Double model load** - daemon-um TTS model-ah load panniduchu (800MB x2).
   Ippo watchdog `RUBY_NO_SPEAK=1` set pannum -> daemon 22MB-la irukkum.

**Knobs (.env):** `RUBY_TTS_SCRIPT=auto|tamil|latin`, `RUBY_TTS_SPEED=1.0-1.3`,
`RUBY_TTS_THREADS=4` (4 best on unga PC; 8 slower), `RUBY_MIC_INDEX=<number>` (mic force panna),
`RUBY_VOICE=cloned|windows`.

### Self-test (enna maarunalum ithu run pannunga)

```bat
python -X utf8 tools\selftest_voice.py        :: 27 checks - voice, Tamil, pacing, fallback
python -X utf8 tools\selftest_voice_loop.py   :: 16 checks - full voice loop (mic simulated)
```

Rendum `RESULT: N pass / 0 fail` nu vandha ellame correct.



