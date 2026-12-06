# Antworten der GPU-Anbieter für Tests

Die Dateien geben Antworten der Compute-Engine-Schnittstelle von Google und der
Instances-Schnittstelle von Scaleway wieder. Sie sind nach den öffentlichen
API-Referenzen beider Anbieter nachgebildet und auf die Felder gekürzt, die die
Steuerung liest. Kennungen, Projekt und Schlüssel sind erfunden.

Echte Aufrufe gegen die Anbieter sind nicht geprüft. Der Stand steht in
`docs/validierung/gpu-anbieter.md`.

| Datei | Anfrage |
|---|---|
| `gce-token.json` | `POST https://oauth2.googleapis.com/token` |
| `gce-instanz-*.json` | `GET …/compute/v1/projects/{p}/zones/{z}/instances/{i}` |
| `gce-vorgang-start.json`, `gce-vorgang-stop.json` | `POST …/instances/{i}/start` und `/stop` |
| `gce-fehler-403.json` | Antwort ohne Berechtigung `compute.instances.start` |
| `scaleway-server-*.json` | `GET https://api.scaleway.com/instance/v1/zones/{z}/servers/{id}` |
| `scaleway-aktion.json` | `POST …/servers/{id}/action` |
| `scaleway-fehler-404.json` | Antwort für eine unbekannte Server-Kennung |
