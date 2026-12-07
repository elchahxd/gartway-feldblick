"""Fehlerklassen mit Meldungen für die Oberfläche in Deutsch und Englisch.

Meldungen enthalten keine internen Einzelheiten und keine Eingabewerte. Jede
Klasse gehört zu einer Fehlerklasse des Betriebs (`error_class`), die auch an
Aufträgen gespeichert wird.
"""

from __future__ import annotations

from typing import Any, ClassVar


class AppError(Exception):
    """Basis aller erwarteten Fehler der Anwendung."""

    status: ClassVar[int] = 500
    code: ClassVar[str] = "interner_fehler"
    error_class: ClassVar[str] = "intern"
    message_de: ClassVar[str] = "Ein interner Fehler ist aufgetreten. Bitte erneut versuchen."
    message_en: ClassVar[str] = "An internal error occurred. Please try again."

    def __init__(self, detail: str | None = None, **context: Any) -> None:
        # detail ist nur für Entwickler bestimmt und darf keine Eingaben enthalten.
        self.detail = detail
        self.context = context
        super().__init__(detail or self.code)

    def payload(self, request_id: str | None) -> dict[str, Any]:
        body: dict[str, Any] = {
            "code": self.code,
            "message": {"de": self.message_de, "en": self.message_en},
        }
        if request_id:
            body["request_id"] = request_id
        fields = self.context.get("fields")
        if fields:
            body["fields"] = fields
        return {"error": body}


class ConfigError(AppError):
    error_class = "konfiguration"
    status = 500
    code = "konfiguration"
    message_de = "Die Anwendung ist nicht vollständig eingerichtet."
    message_en = "The application is not fully configured."


class AuthenticationError(AppError):
    error_class = "anmeldung"
    status = 401
    code = "anmeldung"
    message_de = "Bitte melden Sie sich an."
    message_en = "Please sign in."


class LoginFailedError(AuthenticationError):
    code = "anmeldung_fehlgeschlagen"
    message_de = "E-Mail-Adresse oder Passwort sind nicht korrekt."
    message_en = "Email address or password is incorrect."


class PermissionDeniedError(AppError):
    error_class = "berechtigung"
    status = 403
    code = "berechtigung"
    message_de = "Für diese Aktion fehlt die Berechtigung."
    message_en = "You are not allowed to perform this action."


class CsrfError(PermissionDeniedError):
    code = "csrf"
    message_de = "Die Sitzung ist abgelaufen. Bitte laden Sie die Seite neu."
    message_en = "The session has expired. Please reload the page."


class RateLimitedError(AppError):
    status = 429
    code = "zu_viele_anfragen"
    message_de = "Zu viele Versuche. Bitte warten Sie einen Moment."
    message_en = "Too many attempts. Please wait a moment."


class RequestLimitError(AppError):
    status = 429
    code = "anfragegrenze"
    message_de = "Zu viele Anfragen in kurzer Zeit. Bitte warten Sie einen Moment."
    message_en = "Too many requests in a short time. Please wait a moment."


class NotFoundError(AppError):
    status = 404
    code = "nicht_gefunden"
    message_de = "Der Eintrag wurde nicht gefunden."
    message_en = "The item was not found."


class MethodNotAllowedError(AppError):
    status = 405
    code = "methode_nicht_erlaubt"
    message_de = "Diese Methode ist für die Adresse nicht vorgesehen."
    message_en = "This method is not supported for this address."


class ConflictError(AppError):
    status = 409
    code = "konflikt"
    message_de = "Die Aktion ist im aktuellen Zustand nicht möglich."
    message_en = "This action is not possible in the current state."


class CalibrationNotPossibleError(ConflictError):
    code = "kalibrierung_nicht_moeglich"
    message_de = (
        "Aus diesem Lauf lässt sich keine Kalibrierung übernehmen. Möglich ist das nur für "
        "abgeschlossene Läufe der Artbestimmung mit einem Modell im Kalibrierteil."
    )
    message_en = (
        "No calibration can be adopted from this run. This is only possible for finished "
        "species runs with a single model in the calibration part."
    )


class SimulatorCalibrationError(ConflictError):
    code = "kalibrierung_aus_simulator"
    message_de = (
        "Ein Lauf gegen den Simulator lässt sich nur im Entwicklungsbetrieb als Kalibrierung "
        "übernehmen."
    )
    message_en = "A run against the simulator can only be adopted as calibration in development."


class SurveyClosedError(ConflictError):
    code = "erhebung_abgeschlossen"
    message_de = "Die Erhebung ist abgeschlossen. Nur die Begutachtung ist noch möglich."
    message_en = "The survey is closed. Only expert review is still possible."


class PlotHasPhotosError(ConflictError):
    code = "probeflaeche_mit_fotos"
    message_de = "Der Probefläche sind Fotos zugeordnet. Sie lässt sich nicht entfernen."
    message_en = "Photos are assigned to the plot. It cannot be removed."


class TemplateNameTakenError(ConflictError):
    code = "vorlagenname_vergeben"
    message_de = "Im Projekt gibt es schon eine Vorlage mit diesem Namen."
    message_en = "The project already has a template with this name."


class SensitiveTaxonPresentError(ConflictError):
    code = "taxon_schon_sensibel"
    message_de = "Das Taxon steht schon in der Liste sensibler Taxa."
    message_en = "The taxon is already on the list of sensitive taxa."


class StatusTransitionError(ConflictError):
    code = "statuswechsel"
    message_de = "Dieser Wechsel des Status ist nicht möglich."
    message_en = "This status change is not possible."


class ReviewPendingError(ConflictError):
    code = "zweitpruefung_offen"
    message_de = "Für dieses Ergebnis ist eine Zweitprüfung offen oder keine mehr offen."
    message_en = "A second review is pending for this result, or none is pending anymore."


class ExportNotReadyError(ConflictError):
    code = "export_nicht_fertig"
    message_de = "Der Export ist noch nicht fertig oder ist fehlgeschlagen."
    message_en = "The export is not finished yet or has failed."


class ValidationSetupError(ConflictError):
    code = "validierung_nicht_moeglich"
    message_de = "Der Validierungslauf passt nicht zum Prüfsatz oder ist nicht vorhanden."
    message_en = "The validation run does not match the dataset or does not exist."


class SameReviewerError(ConflictError):
    code = "vier_augen"
    message_de = "Die Zweitprüfung muss eine andere Person übernehmen."
    message_en = "The second review must be done by another person."


class NoGeoreferenceError(ConflictError):
    code = "keine_georeferenz"
    message_de = "Das Foto trägt keine Georeferenz."
    message_en = "The photo has no georeference."


class NoLocationError(ConflictError):
    code = "ohne_ort"
    message_de = "Für das Foto ist kein Aufnahmeort bekannt."
    message_en = "The photo has no known location."


class ValidationFailedError(AppError):
    error_class = "validierung"
    status = 422
    code = "eingabe_ungueltig"
    message_de = "Die Eingabe ist unvollständig oder ungültig."
    message_en = "The input is incomplete or invalid."


class ModelEndpointError(AppError):
    error_class = "modell"
    status = 502
    code = "modell"
    message_de = "Das Sprachmodell antwortet gerade nicht. Bitte später erneut versuchen."
    message_en = "The language model is not responding. Please try again later."


class ModelUnavailableError(ModelEndpointError):
    code = "modell_nicht_erreichbar"
    message_de = "Der Modellserver ist nicht erreichbar."
    message_en = "The model server is not reachable."


class ExternalEndpointBlockedError(ModelEndpointError):
    status = 503
    code = "modell_extern_gesperrt"
    message_de = (
        "Die aktive Modellkonfiguration nutzt einen externen Endpunkt. "
        "Externe Endpunkte sind in dieser Instanz nicht erlaubt."
    )
    message_en = (
        "The active model configuration uses an external endpoint. "
        "External endpoints are not allowed in this instance."
    )


class ModelTimeoutError(ModelEndpointError):
    status = 504
    code = "modell_zeitueberschreitung"
    message_de = "Das Sprachmodell hat nicht rechtzeitig geantwortet."
    message_en = "The language model did not respond in time."


class ModelInvalidResponseError(ModelEndpointError):
    code = "modell_ungueltige_antwort"
    message_de = "Das Sprachmodell hat eine ungültige Antwort geliefert."
    message_en = "The language model returned an invalid response."


class ModelContextTooLongError(ModelEndpointError):
    status = 422
    code = "modell_kontext_zu_lang"
    message_de = "Die Anfrage ist für das Sprachmodell zu lang."
    message_en = "The request is too long for the language model."


class TokenBudgetError(ModelEndpointError):
    status = 429
    code = "modell_tokenbudget"
    message_de = "Das Tokenbudget für diesen Lauf ist aufgebraucht."
    message_en = "The token budget for this run is used up."


class ModelStreamAbortedError(ModelEndpointError):
    code = "modell_abbruch"
    message_de = "Die Antwort des Sprachmodells wurde unterbrochen."
    message_en = "The response of the language model was interrupted."


class StructuredOutputError(ModelInvalidResponseError):
    code = "modell_struktur"
    message_de = "Das Sprachmodell hat keine verwertbare strukturierte Antwort geliefert."
    message_en = "The language model did not return a usable structured response."


class FileRejectedError(AppError):
    error_class = "datei"
    status = 422
    code = "datei_abgelehnt"
    message_de = "Die Datei wurde nicht angenommen."
    message_en = "The file was not accepted."


class FileTypeError(FileRejectedError):
    code = "datei_typ"
    message_de = (
        "Dieser Dateityp wird nicht unterstützt. Erlaubt sind JPEG, PNG, WebP, GeoTIFF und ZIP."
    )
    message_en = "This file type is not supported. Allowed are JPEG, PNG, WebP, GeoTIFF and ZIP."


class FileTooLargeError(FileRejectedError):
    status = 413
    code = "datei_zu_gross"
    message_de = "Die Datei ist zu groß."
    message_en = "The file is too large."


class RequestTooLargeError(AppError):
    error_class = "datei"
    status = 413
    code = "anfrage_zu_gross"
    message_de = "Die Anfrage ist zu groß. Bitte weniger Fotos auf einmal hochladen."
    message_en = "The request is too large. Please upload fewer photos at once."


class ImageTooLargeError(FileRejectedError):
    code = "bild_zu_gross"
    message_de = "Das Bild hat zu viele Pixel."
    message_en = "The image has too many pixels."


class ArchiveRejectedError(FileRejectedError):
    code = "archiv_abgelehnt"
    message_de = "Das ZIP-Archiv enthält ungültige Pfade oder überschreitet die Grenzen."
    message_en = "The ZIP archive contains invalid paths or exceeds the limits."


class ReportFileTypeError(FileRejectedError):
    code = "bericht_kein_pdf"
    message_de = "Berichte werden nur als PDF angenommen."
    message_en = "Reports are only accepted as PDF."


class ReportExistsError(ConflictError):
    code = "bericht_vorhanden"
    message_de = "Dieser Bericht liegt im Projekt bereits vor."
    message_en = "This report already exists in the project."


class ReportBusyError(ConflictError):
    code = "bericht_in_arbeit"
    message_de = "Der Bericht wird gerade verarbeitet."
    message_en = "The report is being processed."


class DuplicateFileError(FileRejectedError):
    status = 409
    code = "dublette"
    message_de = "Dieses Foto liegt im Projekt bereits vor."
    message_en = "This photo already exists in the project."


class GeoreferenceError(FileRejectedError):
    code = "georeferenz_ungueltig"
    message_de = (
        "Die Georeferenz des GeoTIFF lässt sich nicht auswerten, etwa wegen eines unbekannten "
        "oder benutzerdefinierten Bezugssystems. Bitte mit einem EPSG-Code exportieren oder ohne "
        "Georeferenz hochladen."
    )
    message_en = (
        "The georeference of the GeoTIFF cannot be evaluated, for example because of an unknown "
        "or user-defined reference system. Please export it with an EPSG code or upload it "
        "without georeference."
    )


class ConcurrentUploadError(FileRejectedError):
    status = 409
    code = "gleichzeitig_hochgeladen"
    message_de = (
        "Dieselbe Datei wird gerade in einer anderen Anfrage aufgenommen. "
        "Fehlt sie danach im Projekt, bitte erneut hochladen."
    )
    message_en = (
        "The same file is being added by another request. "
        "If it is missing from the project afterwards, please upload it again."
    )


class WorkerError(AppError):
    error_class = "worker"
    status = 409
    code = "worker"
    message_de = "Der Auftrag passt nicht zum Zustand des Workers."
    message_en = "The job does not match the state of the worker."


class WorkerAuthError(WorkerError):
    error_class = "worker"
    status = 401
    code = "worker_token"
    message_de = "Das Worker-Token ist ungültig."
    message_en = "The worker token is invalid."


class LeaseLostError(WorkerError):
    code = "lease_verloren"
    message_de = "Der Auftrag ist diesem Worker nicht mehr zugeteilt."
    message_en = "The job is no longer assigned to this worker."


class JobCancelledConflictError(WorkerError):
    code = "auftrag_abgebrochen"
    message_de = "Der Auftrag wurde abgebrochen. Das Ergebnis wird nicht übernommen."
    message_en = "The job was cancelled. The result is not accepted."


class DuplicateResultError(WorkerError):
    code = "ergebnis_doppelt"
    message_de = "Für diesen Auftrag wurde bereits ein anderes Ergebnis übernommen."
    message_en = "A different result has already been accepted for this job."


class ResultInvalidError(WorkerError):
    status = 422
    code = "ergebnis_ungueltig"
    message_de = "Das Ergebnis entspricht nicht dem Schema der Analyseart."
    message_en = "The result does not match the schema of the analysis kind."


class ProtocolVersionError(WorkerError):
    code = "protokoll_version"
    message_de = "Der Worker spricht eine andere Protokollversion."
    message_en = "The worker uses a different protocol version."


class SignedUrlError(AppError):
    error_class = "worker"
    status = 403
    code = "adresse_ungueltig"
    message_de = "Die Adresse ist abgelaufen oder ungültig."
    message_en = "The address has expired or is invalid."


class JobStateError(ConflictError):
    code = "auftrag_zustand"
    message_de = "Der Auftrag ist bereits abgeschlossen."
    message_en = "The job has already finished."


class AnalysisModelError(AppError):
    error_class = "modell"
    status = 502
    code = "analysemodell"
    message_de = "Die Analyse ist mit einem Modellfehler abgebrochen."
    message_en = "The analysis stopped with a model error."


class GpuProviderError(AppError):
    error_class = "gpu_anbieter"
    status = 502
    code = "gpu_anbieter"
    message_de = "Der GPU-Anbieter hat die Anfrage nicht ausgeführt."
    message_en = "The GPU provider did not execute the request."


class GpuBudgetError(GpuProviderError):
    status = 409
    code = "gpu_budget"
    message_de = "Das Monatsbudget für die GPU ist erreicht. Aufträge für die GPU warten."
    message_en = "The monthly GPU budget is used up. GPU jobs are waiting."


class GpuNotControlledError(GpuProviderError):
    status = 409
    code = "gpu_dauerbetrieb"
    message_de = "Für diese Installation ist keine GPU-Steuerung eingerichtet."
    message_en = "No GPU control is configured for this installation."


class ExternalServiceError(AppError):
    error_class = "externer_dienst"
    status = 502
    code = "externer_dienst"
    message_de = "Ein externer Informationsdienst ist nicht erreichbar."
    message_en = "An external information service is not reachable."


class ServiceDisabledError(ExternalServiceError):
    status = 503
    code = "dienst_abgeschaltet"
    message_de = "Dieser Informationsdienst ist abgeschaltet oder die Instanz arbeitet offline."
    message_en = "This information service is switched off or the instance is offline."


ERROR_CLASSES = (
    "konfiguration",
    "anmeldung",
    "berechtigung",
    "datei",
    "worker",
    "modell",
    "gpu_anbieter",
    "externer_dienst",
    "validierung",
    "intern",
)


class LogoRejectedError(ValidationFailedError):
    code = "logo_ungueltig"
    message_de = "Das Logo ist kein gültiges SVG oder überschreitet eine Grenze."
    message_en = "The logo is not a valid SVG or exceeds a limit."


class OwnAccountError(ConflictError):
    code = "eigenes_konto"
    message_de = "Das eigene Konto lässt sich hier weder sperren noch herabstufen."
    message_en = "Your own account cannot be locked or downgraded here."


class AccountExistsError(ConflictError):
    code = "konto_vorhanden"
    message_de = "Ein Konto mit dieser E-Mail-Adresse besteht bereits."
    message_en = "An account with this email address already exists."
