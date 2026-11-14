"""Inventario temporal para el modelo NHL. Solo escribe diagnostics/model-history/.

No entrena, no pronostica y no convierte frecuencias históricas en probabilidades.
La revisión del historial usa el primer padre de HEAD; informa cualquier límite.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "diagnostics/model-history"
INPUTS = ("context", "advanced", "special_teams", "goalies", "goalie_starters", "lineups", "players")
DEFAULT_DOCUMENT_MAX_BYTES = 50_000_000
INPUT_DOCUMENT_MAX_BYTES = {"players": 200_000_000}
BLOCKED = {"LIVE", "CRIT", "FINAL", "OFF", "CNCL", "CANC"}
PENDING = {"FUT", "PRE"}
CONTRACT = {
    "visible_title": "Modelo predictivo",
    "tabs": ["Resumen", "Goles", "Mercados", "Jugadores", "Escenarios", "Fiabilidad"],
    "primary_target": {
        "id": "home_win_including_ot_so", "definition": "Victoria final del local, incluida prórroga y shootout.",
        "label": "1 si el marcador oficial final del local supera al visitante; 0 en el caso contrario.",
        "away_probability": "1 menos la probabilidad de victoria final del local, cuando exista un modelo evaluable.",
        "regular_season_and_playoffs": "Se identificarán y evaluarán por separado; no se mezclan reglas de desempate.",
    },
    "visible_regulation_winner": False,
    "other_targets": {
        "goals_totals_puck_line": "Goles de equipos y total: marcador final oficial con OT/SO; candidato de medias y MAE pendientes. Probabilidades de totales y puck line pendientes; no se publica ninguna probabilidad.",
        "player_sog": "Candidato posterior: SOG oficiales por aparición, incluyendo OT y excluyendo shootout; DNP ausente, no cero.",
        "player_goals_points_assists": "Pendientes de cobertura, definición y validación específicas.",
    },
    "validation_status": "Validación pendiente",
    "brier_score": None, "mae": None, "calibration": None, "confidence": None,
    "prediction_records": "Este diagnóstico no crea predicciones ni reconstruye predicciones publicadas que no existen.",
    "future_validation": "Separación temporal por fecha, referencias sencillas y evaluación fuera de muestra; ajustes y calibración solo con pasado.",
    "state_freshness": "La publicación futura incorporará proyecciones, historial, versión y validación a Estado/Vigencia. Este paso es un diagnóstico manual sin datos de producción nuevos.",
}


def instant(value):
    if not isinstance(value, str):
        raise ValueError("Fecha ausente o no textual")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Fecha sin zona horaria")
    return parsed.astimezone(timezone.utc)


def git(*args, optional=False):
    process = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=90)
    if process.returncode:
        if optional:
            return None
        raise ValueError("No se pudo consultar Git: " + " ".join(args[:2]))
    return process.stdout


def decode_document(raw, *, max_bytes=DEFAULT_DOCUMENT_MAX_BYTES):
    if raw is None:
        return None
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("Límite de documento no válido")
    if len(raw) > max_bytes:
        raise ValueError("Documento mayor de " + str(max_bytes // 1_000_000) + " MB")
    def invalid(value):
        raise ValueError("JSON no finito: " + value)
    value = json.loads(raw, parse_constant=invalid)
    if not isinstance(value, dict):
        raise ValueError("Documento JSON sin objeto raíz")
    return value


def decode_source_document(name, raw):
    """Límite explícito por fuente; preserva contenido y validación JSON."""
    try:
        return decode_document(raw, max_bytes=INPUT_DOCUMENT_MAX_BYTES.get(name, DEFAULT_DOCUMENT_MAX_BYTES))
    except (ValueError, TypeError) as error:
        raise ValueError(name + ": " + str(error)) from error


@lru_cache(maxsize=64)
def schedule_at(commit):
    return decode_document(git("show", commit + ":data/nhl/schedule.json", optional=True))


def pregame_evidence(name, document, game, committed_at):
    """Revisa disponibilidad temporal; no certifica que las variables sean modelables."""
    gid = str(game.get("id"))
    if document.get("schema_version") != 1:
        return None, "schema_unverified"
    if document.get("date") != game.get("gameDate"):
        return None, "different_date"
    if game.get("gameState") not in PENDING or game.get("gameScheduleState") == "PPD":
        return None, "not_pregame_in_saved_schedule"
    start = instant(game["startTimeUTC"])
    commit_time = instant(committed_at)
    if commit_time >= start:
        return None, "committed_at_or_after_start"
    pair = document.get("games", {}).get(gid)
    if not isinstance(pair, dict) or (name != "context" and str(pair.get("game_id")) != gid):
        return None, "no_matching_pair"
    for side in ("away", "home"):
        if pair.get(side, {}).get("team_id") != game[side + "Team"]["id"]:
            return None, "different_team"
        if name == "context":
            form = pair[side].get("form", {})
            if str(form.get("reference_game_id")) != gid:
                return None, "no_matching_context_reference"
            if instant(form.get("reference_start_time_utc")) != start:
                return None, "different_start_time"
    if pair.get("status") in {"no_pregame_snapshot", "no_pregame_candidate"}:
        return None, "no_pregame_snapshot"
    if name in {"lineups", "players"} and (document.get("mode") != "production" or pair.get("status") != "pregame_snapshot"):
        return None, "not_production_snapshot"
    expected_start = pair.get("start_time_utc") or pair.get("reference_start_time_utc") or pair.get("cutoff_start_time_utc")
    if expected_start is not None and instant(expected_start) != start:
        return None, "different_start_time"
    if name in {"advanced", "special_teams", "goalies", "players"}:
        if pair.get("cutoff_exclusive") is not True:
            return None, "unverified_cutoff"
        cutoff = start.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        if name != "special_teams" and pair.get("cutoff_date") != cutoff:
            return None, "different_cutoff_date"
        # Comprueba referencias a los partidos; no se usa una ventana que incluya su propio objetivo.
        pending = [pair]
        while pending:
            item = pending.pop()
            for key, value in item.items():
                if key in {"game_ids", "expected_game_ids"} and isinstance(value, list) and gid in map(str, value):
                    return None, "target_in_feature_history"
                if isinstance(value, dict):
                    pending.append(value)
    timestamps = {"document_updated_at": document.get("updated_at")}
    for key in ("observed_at", "checked_at"):
        if pair.get(key) is not None:
            timestamps[key] = pair[key]
    for value in timestamps.values():
        captured = instant(value)
        # Git registra segundos enteros; una captura .500 del mismo segundo no es futura.
        if captured >= start or captured.replace(microsecond=0) > commit_time:
            return None, "timestamp_not_available_before_publication"
    return {
        "game_id": gid, "start_time_utc": game["startTimeUTC"],
        "away_team_id": game["awayTeam"]["id"], "home_team_id": game["homeTeam"]["id"],
        "season": game.get("season"), "game_type": game.get("gameType"),
        "document_updated_at": document.get("updated_at"), "observed_at": pair.get("observed_at"),
        "checked_at": pair.get("checked_at"), "committed_at": committed_at,
        "schema_version": document.get("schema_version"), "calculation_version": document.get("calculation_version"),
        "pair_coverage_verified": pair.get("coverage_verified"),
        "document_coverage_verified": document.get("coverage_verified"),
        "refresh_error": pair.get("refresh_error"),
        "quality_review": "Disponibilidad temporal solamente; falta comprobar variables, cobertura y versiones para cada modelo.",
    }, None


def final_result(game, document, committed_at):
    if game.get("gameState") not in {"FINAL", "OFF"}:
        return None
    start = instant(game["startTimeUTC"])
    if instant(document["updated_at"]) < start or instant(committed_at) < start:
        return None
    away, home = game["awayTeam"].get("score"), game["homeTeam"].get("score")
    if type(away) is not int or type(home) is not int or min(away, home) < 0 or away == home:
        return None
    finish = game.get("periodDescriptor", {}).get("periodType")
    return {
        "game_id": str(game["id"]), "start_time_utc": game["startTimeUTC"],
        "away_team_id": game["awayTeam"]["id"], "home_team_id": game["homeTeam"]["id"],
        "season": game.get("season"), "game_type": game.get("gameType"),
        "away_final_score": away, "home_final_score": home, "home_win_including_ot_so": int(home > away),
        "finish": finish if finish in {"REG", "OT", "SO"} else None,
        "document_updated_at": document["updated_at"], "committed_at": committed_at,
        "goals_definition": "Marcador final tal como se recibió de NHL; este diagnóstico no deduce goles reglamentarios ni reglas de liquidación.",
    }


def current_inventory(root):
    result = {}
    for name in ("schedule",) + INPUTS:
        path = root / "data/nhl" / (name + ".json")
        if not path.exists():
            result[name] = {"status": "absent"}
            continue
        try:
            raw = path.read_bytes()
            data = decode_source_document(name, raw)
            row = {"status": "present", "sha256": hashlib.sha256(raw).hexdigest(), "date": data.get("date"),
                   "updated_at": data.get("updated_at"), "games": len(data.get("games", {})),
                   "coverage_verified": data.get("coverage_verified"), "structural_coverage_complete": data.get("structural_coverage_complete")}
            if name == "players":
                row.update(counts=data.get("counts"), official_coverage_policy=data.get("official_coverage_policy"),
                           unsupported_metrics=data.get("unsupported_metrics"))
                issues = Counter()
                for pair in data.get("games", {}).values():
                    for side in ("away", "home"):
                        for player in pair.get(side, {}).get("players", {}).values():
                            for period in player.get("periods", {}).values():
                                for situation in period.get("situations", {}).values():
                                    issues.update(i.get("reason", "unspecified") for i in situation.get("issues", []))
                row["issue_counts_by_window_and_situation"] = dict(issues)
            result[name] = row
        except (ValueError, TypeError, KeyError, OSError) as error:
            result[name] = {"status": "unreadable", "error": type(error).__name__ + ": " + str(error)}
    return result


def matches_result(evidence, result):
    keys = ("game_id", "start_time_utc", "away_team_id", "home_team_id", "season", "game_type")
    return all(evidence.get(key) == result.get(key) for key in keys)


def assemble(records, results):
    rows = []
    for gid in sorted(set(records) | set(results)):
        evidence = records.get(gid, {})
        label = results.get(gid)
        aligned = {name: value for name, value in evidence.items() if label is None or matches_result(value, label)}
        rows.append({"game_id": gid, "input_evidence": evidence, "final_result": label,
                     "temporally_available_inputs": sorted(aligned), "missing_inputs": sorted(set(INPUTS) - set(aligned)),
                     "input_result_mismatches": sorted(set(evidence) - set(aligned)),
                     "all_seven_inputs_and_final_result": bool(label and set(aligned) == set(INPUTS)),
                     "model_training_eligible": None,
                     "eligibility_note": "La elegibilidad requiere revisión de calidad y definiciones; coincidencia temporal no basta."})
    return rows


def audit(max_versions):
    if git("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("Se necesita checkout con fetch-depth: 0 para revisar el historial")
    report = {"schema_version": 1, "status": "history_inventory_requires_review", "updated_at": datetime.now(timezone.utc).isoformat(),
              "head": git("rev-parse", "HEAD").decode().strip(), "scope": "first_parent_history_of_checked_out_main",
              "max_versions_per_file": max_versions, "current_inputs": current_inventory(ROOT), "contract": CONTRACT,
              "files": {}, "limitations": [
                  "Se examinan versiones guardadas en Git, no toda descarga que haya existido.",
                  "Las fechas Git y de los datos aportan evidencia de disponibilidad; no son una prueba criptográfica de publicación.",
                  "El límite se informa por archivo; una revisión truncada no es un censo completo.",
                  "Se selecciona la última evidencia temporal por archivo y partido; aún no es un dataset conjunto validado.",
                  "Versiones antiguas pueden tener definiciones distintas: se conservan schema_version y calculation_version.",
                  "Los resultados solo se recuperan de calendarios finales guardados; su ausencia no se rellena con ceros.",
                  "No se reconstruyen titulares ni bajas históricos a partir de información posterior.",
                  "Este informe no evalúa modelos y no calcula Brier, MAE, calibración o confianza.",
              ]}
    records, results = defaultdict(dict), {}
    for name in ("schedule",) + INPUTS:
        path = "data/nhl/" + name + ".json"
        lines = git("log", "--first-parent", "--format=%H%x09%cI", "--max-count=" + str(max_versions + 1), "HEAD", "--", path).decode().splitlines()
        meta = {"versions_scanned": 0, "truncated": len(lines) > max_versions, "accepted_game_versions": 0,
                "rejections": {}, "errors": [], "newest_commit": None, "oldest_commit": None}
        rejects = Counter()
        for line in lines[:max_versions]:
            commit, committed_at = line.split("\t")
            meta["versions_scanned"] += 1
            if meta["newest_commit"] is None:
                meta["newest_commit"] = {"sha": commit, "committed_at": committed_at}
            meta["oldest_commit"] = {"sha": commit, "committed_at": committed_at}
            try:
                raw = git("show", commit + ":" + path, optional=True)
                document = decode_source_document(name, raw)
                schedule = document if name == "schedule" else schedule_at(commit)
                if document is None or schedule is None:
                    rejects["file_deleted_or_no_saved_schedule"] += 1
                    continue
                if not isinstance(schedule.get("games"), list):
                    raise ValueError("Calendario sin lista de partidos")
                file_sha256 = hashlib.sha256(raw).hexdigest()
                if name == "schedule":
                    for game in schedule["games"]:
                        label = final_result(game, document, committed_at)
                        if label:
                            gid = label["game_id"]
                            label["commit"] = commit
                            if gid not in results or instant(label["committed_at"]) > instant(results[gid]["committed_at"]):
                                results[gid] = label
                            meta["accepted_game_versions"] += 1
                    continue
                for game in schedule["games"]:
                    try:
                        evidence, reason = pregame_evidence(name, document, game, committed_at)
                    except (ValueError, KeyError, TypeError, AttributeError):
                        rejects["malformed_game_or_timestamp"] += 1
                        continue
                    if evidence is None:
                        rejects[reason] += 1
                        continue
                    evidence.update(commit=commit, file_sha256=file_sha256)
                    gid = str(game["id"])
                    old = records[gid].get(name)
                    if old is None or instant(evidence["committed_at"]) > instant(old["committed_at"]):
                        records[gid][name] = evidence
                    meta["accepted_game_versions"] += 1
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                rejects["unreadable_revision"] += 1
                if len(meta["errors"]) < 10:
                    meta["errors"].append({"commit": commit, "error": type(error).__name__ + ": " + str(error)})
        meta["rejections"] = dict(rejects)
        report["files"][name] = meta
        print(name, "versiones:", meta["versions_scanned"], "límite alcanzado:", meta["truncated"], flush=True)
    rows = assemble(records, results)
    report["games"] = rows
    report["counts"] = {"unique_games_with_any_input": len(records), "unique_games_with_final_result": len(results),
                        "games_with_all_inputs_and_final_result": sum(r["all_seven_inputs_and_final_result"] for r in rows),
                        "games_with_input_and_final_result": sum(bool(r["temporally_available_inputs"] and r["final_result"]) for r in rows),
                        "games_by_input": {name: sum(name in r["temporally_available_inputs"] for r in rows) for name in INPUTS},
                        "model_predictions_evaluated": None}
    report["history_scan_complete_within_scope"] = not any(m["truncated"] or m["rejections"].get("unreadable_revision") or
                                                             m["rejections"].get("malformed_game_or_timestamp") for m in report["files"].values())
    return report


def summary(report):
    lines = ["# Historial disponible para Modelo predictivo", "", "Objetivo principal: victoria final, incluida prórroga y shootout.",
             "", "Diagnóstico de disponibilidad; validación del modelo pendiente.", "", "| Archivo | Versiones revisadas | Límite alcanzado |", "| --- | ---: | --- |"]
    lines += ["| " + name + " | " + str(m["versions_scanned"]) + " | " + ("Sí" if m["truncated"] else "No") + " |" for name, m in report["files"].items()]
    counts = report["counts"]
    lines += ["", "Partidos únicos con alguna entrada prepartido: " + str(counts["unique_games_with_any_input"]),
              "Partidos con resultado final recuperado: " + str(counts["unique_games_with_final_result"]),
              "Partidos con las siete entradas y resultado final: " + str(counts["games_with_all_inputs_and_final_result"]),
              "", "Estas coincidencias requieren revisar calidad y versiones; no son predicciones evaluadas.",
              "", "Brier: — · MAE: — · Calibración: Validación pendiente.", "", "## Límites", ""]
    lines += ["- " + line for line in report["limitations"]]
    return "\n".join(lines) + "\n"


def main():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise SystemExit("Ejecutar este diagnóstico desde GitHub Actions.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-versions", type=int, default=1000)
    args = parser.parse_args()
    if not 1 <= args.max_versions <= 10000:
        raise ValueError("El límite debe estar entre 1 y 10000 versiones por archivo")
    OUT.mkdir(parents=True, exist_ok=True)
    report = audit(args.max_versions)
    (OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    text = summary(report)
    (OUT / "summary.md").write_text(text, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
            stream.write(text)
    print(json.dumps(report["counts"], ensure_ascii=False), flush=True)
    print("Informe generado. Rendimiento predictivo: Validación pendiente.", flush=True)


if __name__ == "__main__":
    main()
