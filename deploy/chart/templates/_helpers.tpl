{{- define "labels" -}}
{ app.kubernetes.io/name: sherlost, app.kubernetes.io/instance: {{ .root.Release.Name }}, app.kubernetes.io/component: {{ .part }} }
{{- end }}

{{- define "all-labels" -}}
{{ include "labels" . | trimSuffix " }" }}, app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}, app.kubernetes.io/managed-by: {{ .root.Release.Service }} }
{{- end }}

{{- define "secret" -}}
{{ .Values.existingSecret | default (printf "%s-secrets" .Release.Name) }}
{{- end }}

{{/* What the web app, the workers and the demo job all need. */}}
{{- define "env" -}}
envFrom:
  - configMapRef: { name: {{ .Release.Name }}-settings }
  - secretRef: { name: {{ include "secret" . }} }
{{- end }}

{{/* New settings or secrets have to reach the copies that are already running. */}}
{{- define "settings-sum" -}}
sherlost/images: {{ .Values.imagesVersion | quote }}
sherlost/settings: {{ list (include (print $.Template.BasePath "/settings.yaml") .) .Values.mail .Values.signIn .Values.stores | toJson | sha256sum | trunc 16 }}
{{- end }}

{{- define "safe" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
runAsNonRoot: true
runAsUser: 10001
capabilities: { drop: [ALL] }
seccompProfile: { type: RuntimeDefault }
{{- end }}

{{/* Copies of the same thing should not all be on the same machine. */}}
{{- define "spread" -}}
topologySpreadConstraints:
  - maxSkew: 1
    topologyKey: kubernetes.io/hostname
    whenUnsatisfiable: ScheduleAnyway
    labelSelector: { matchLabels: { app.kubernetes.io/instance: {{ .root.Release.Name }}, app.kubernetes.io/component: {{ .part }} } }
{{- end }}

{{/* One disk for one of the stores. */}}
{{- define "disk" -}}
volumeClaimTemplates:
  - metadata: { name: data }
    spec:
      accessModes: [ReadWriteOnce]
      {{- with .root.Values.stores.storageClass }}
      storageClassName: {{ . }}
      {{- end }}
      resources: { requests: { storage: {{ .size }} } }
{{- end }}
