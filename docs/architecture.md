# Arquitectura — mo_trading

## Visión General

`mo_trading` implementa un pipeline modular para predecir la volatilidad realizada de **BTC/USDT** en un horizonte de **24 horas** usando velas de **1 hora**, evolucionando en fases controladas desde un MVP minimalista hasta un sistema MLOps con API REST desplegable en local y VPS.

```mermaid
flowchart LR
    subgraph Data["1. Datos"]
        EX["Binance (ccxt)"] --> ING["Ingesta Incremental"]
        ING --> VAL["Validación OHLCV + Gaps 1h"]
        VAL --> RAW["data/raw/btcusdt_1h.parquet"]
    end

    subgraph Train["2. Entrenamiento y MLOps"]
        RAW --> FEAT["features/volatility.py<br/>(causales, sin target)"]
        RAW --> TGT["labeling/volatility_target.py<br/>(solo training)"]
        FEAT --> WF["Walk-Forward + Holdout<br/>(gap=24h)"]
        TGT --> WF
        WF --> GATE{"Puerta de Aceptación<br/>+ Champion vs Challenger"}
        GATE -- "Aprobado" --> REG["MLflow Registry (@champion)<br/>+ Bundle local"]
        GATE -- "Rechazado" --> REJ["MLflow Run (rechazado)"]
    end

    subgraph Serving["3. Inferencia, API y Monitoreo"]
        REG --> INF["inference/predictor.py"]
        EX --> INF
        INF --> API["FastAPI (local -> VPS)"]
        INF --> MON["monitoring/tracker.py<br/>(Evaluación T+24h + Drift)"]
    end
```

## Estructura del Repositorio

```text
mo_trading/
├── GEMINI.md                 # Reglas mínimas y particularidades del repo
├── HANDOFF.md                # Foto viva de estado entre sesiones
├── README.md                 # Guía rápida
├── pyproject.toml            # Dependencias MVP, CLI, Ruff y Pytest
├── .agents/skills/           # Skills bajo demanda (sdd, handoff)
├── specs/                    # Especificaciones y planes por feature (SDD)
├── config/config.yaml        # Única fuente de verdad de parámetros
├── docs/
│   ├── constitucion.md       # Principios innegociables (v2.0)
│   ├── architecture.md       # Este documento
│   └── api_contract.md       # Contrato oficial de la API
├── src/mo_trading/
│   ├── cli.py                # Entrypoint único `mo-trading`
│   ├── config.py             # Carga y validación Pydantic (+ MO_TRADING_CONFIG)
│   ├── data/                 # Ingesta (ccxt) y validación de calidad/gaps
│   ├── labeling/             # Construcción del target futuro (solo training)
│   ├── features/             # Features causales compartidas train/serve
│   ├── training/             # Splits temporales, baselines, pipeline, evaluación y MLflow
│   ├── inference/            # [Fase 3] Carga del champion, caché y predicción tipada
│   ├── api/                  # [Fase 3] Capa HTTP FastAPI
│   └── monitoring/           # [Fase 4] Registro de predicciones y evaluación T+24h
├── scripts/train_model.py    # Wrapper de compatibilidad hacia `mo-trading train`
├── notebooks/                # Registro histórico de exploración (solo lectura)
└── tests/                    # Pruebas automatizadas por módulo
```

## Roadmap por Fases

| Fase | Objetivo | Entregables Clave |
| --- | --- | --- |
| **Fase 0** | Estructura y estándares mínimos | Dependencias MVP limpias, `config.yaml` portable, CLI `mo-trading`, gobernanza v2.0, tests base. |
| **Fase 1** | Consolidación del MVP ML | Ingesta incremental, `data/validation.py` (manejo de gaps 1h), `features/` desacoplado de `labeling/`, `gap_holdout=24`, métricas `MAE/RMSE/QLIKE/R²`, evaluación de calibración/log-target y regeneración limpia de dataset y modelo. |
| **Fase 2** | MLOps Core | MLflow Registry con firmas y alias `@champion`, política Champion vs Challenger, bundle determinístico de inferencia, CI con GitHub Actions. |
| **Fase 3** | API REST y Contenedorización | `inference/predictor.py`, FastAPI (`/health`, `/model/info`, `/predict/latest`, `/predict`), `tests/test_api.py`, `Dockerfile` y `docker-compose.yml`. |
| **Fase 4** | Monitoreo Online y Retraining | Log de predicciones, cálculo automático de ground truth a T+24h (`MAE_prod`, `QLIKE_prod`), detección de drift y reentrenamiento programable en local/VPS. |

## Portabilidad Local → VPS

- Toda ruta (`data/`, `models/`, `mlflow.db`) se resuelve relativa a `PROJECT_ROOT` o mediante ruta absoluta configurable.
- La variable de entorno `MO_TRADING_CONFIG` permite inyectar una configuración específica de entorno (desarrollo, staging, VPS) sin tocar código.
- La API en Fase 3 cargará exclusivamente el bundle del modelo `@champion` desde volumen/disco, sin depender de un servidor MLflow activo en runtime.
