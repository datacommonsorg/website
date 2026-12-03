{{/*
Expand the name of the chart.
*/}}
{{- define "dc-website.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "dc-website.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "dc-website.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "dc-website.labels" -}}
helm.sh/chart: {{ include "dc-website.chart" . }}
{{ include "dc-website.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Validate an optional Cloud Armor security policy name (RFC 1035 lowercase label, 1-63 chars).
Expects a dict with "name" (values path for error messages) and "value".
Shared so staging/prod (ingress.enabled: false) are validated alongside single-cluster charts.
*/}}
{{- define "dc-website.validateSecurityPolicy" -}}
{{- $policy := .value -}}
{{- if $policy -}}
  {{- $err := printf "Invalid %s %v: must be a Cloud Armor policy name (RFC 1035 lowercase label, 1-63 chars, no '/')" .name $policy -}}
  {{- if not (kindIs "string" $policy) -}}
    {{- fail $err -}}
  {{- else if not (regexMatch "^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$" $policy) -}}
    {{- fail $err -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Validate an optional GCP SSL certificate name or comma-separated list of certificate names
(each entry an RFC 1035 lowercase label, 1-63 chars, no empty entries or duplicates).
Expects a dict with "name" (values path for error messages) and "value".
*/}}
{{- define "dc-website.validatePreSharedCerts" -}}
{{- $certs := .value -}}
{{- if $certs -}}
  {{- $err := printf "Invalid %s %v: must be a comma-separated list of GCP SSL certificate names (RFC 1035 lowercase labels, 1-63 chars, no '/', no empty or duplicate entries)" .name $certs -}}
  {{- if not (kindIs "string" $certs) -}}
    {{- fail $err -}}
  {{- end -}}
  {{- $seen := dict -}}
  {{- range (splitList "," $certs) -}}
    {{- $cert := trim . -}}
    {{- if or (not $cert) (not (regexMatch "^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$" $cert)) (hasKey $seen $cert) -}}
      {{- fail $err -}}
    {{- end -}}
    {{- $_ := set $seen $cert true -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Validate an optional reCAPTCHA Enterprise site key ID (characters [A-Za-z0-9_-]+).
Expects a dict with "name" (values path for error messages) and "value".
*/}}
{{- define "dc-website.validateRecaptchaSiteKey" -}}
{{- $key := .value -}}
{{- if $key -}}
  {{- $err := printf "Invalid %s %v: must be a site key ID matching [A-Za-z0-9_-]+" .name $key -}}
  {{- if not (kindIs "string" $key) -}}
    {{- fail $err -}}
  {{- else if not (regexMatch "^[A-Za-z0-9_-]+$" $key) -}}
    {{- fail $err -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Validate a GCS bucket name: 3-222 chars of [a-z0-9._-], starting and ending
with [a-z0-9], with 1-63 char dot-separated labels (caps dotless buckets at 63
chars and rejects consecutive dots).
Expects a dict with "name" (values path) and "value" (bucket string).
*/}}
{{- define "dc-website.validateGcsBucketName" -}}
{{- $bucket := .value -}}
{{- $validShape := regexMatch "^[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]$" $bucket -}}
{{- $validLabels := regexMatch "^[a-z0-9_-]{1,63}(\\.[a-z0-9_-]{1,63})*$" $bucket -}}
{{- if not (and $validShape $validLabels) -}}
  {{- fail (printf "Invalid %s: bucket %q must be 3-222 chars of [a-z0-9._-], start/end with [a-z0-9], with 1-63 char dot-separated labels" .name $bucket) -}}
{{- end -}}
{{- end -}}

{{/*
Validate an optional GCS directory ("<bucket>" or "<bucket>/<prefix>") holding
Discover runtime config (agent-config.json and optional prompts/*.md).
Expects a dict with "name" (values path for error messages) and "value".
*/}}
{{- define "dc-website.validateConfigGcsDir" -}}
{{- $name := .name -}}
{{- $dir := .value -}}
{{- if and (not (kindIs "invalid" $dir)) (not (kindIs "string" $dir)) -}}
  {{- fail (printf "Invalid %s %#v: must be a string" $name $dir) -}}
{{- end -}}
{{- if $dir -}}
  {{- if contains "://" $dir -}}
    {{- fail (printf "Invalid %s %q: omit the URI scheme (e.g. 'gs://')" $name $dir) -}}
  {{- end -}}
  {{- if or (hasPrefix "/" $dir) (hasSuffix "/" $dir) (contains "//" $dir) -}}
    {{- fail (printf "Invalid %s %q: must not have leading, trailing, or consecutive '/'" $name $dir) -}}
  {{- end -}}
  {{- if regexMatch "[\\s?#\\\\]" $dir -}}
    {{- fail (printf "Invalid %s %q: must not contain whitespace, '?', '#', or '\\'" $name $dir) -}}
  {{- end -}}
  {{- if hasSuffix ".json" (lower $dir) -}}
    {{- fail (printf "Invalid %s %q: pass a directory prefix, not a .json object path" $name $dir) -}}
  {{- end -}}
  {{- $segments := splitList "/" $dir -}}
  {{- include "dc-website.validateGcsBucketName" (dict "name" $name "value" (first $segments)) -}}
  {{- if or (has "." $segments) (has ".." $segments) -}}
    {{- fail (printf "Invalid %s %q: must not contain '.' or '..' path segments" $name $dir) -}}
  {{- end -}}
{{- end -}}
{{- end -}}

{{/*
Selector labels
*/}}
{{- define "dc-website.selectorLabels" -}}
app.kubernetes.io/name: {{ include "dc-website.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Pod-level securityContext fields.
*/}}
{{- define "dc-website.podSecurityContext" -}}
securityContext:
  runAsNonRoot: true
  seccompProfile:
    type: RuntimeDefault
{{- end }}

{{/*
Container-level securityContext fields. Expects a dict with "uid" and "gid".
*/}}
{{- define "dc-website.containerSecurityContext" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  runAsNonRoot: true
  runAsUser: {{ .uid }}
  runAsGroup: {{ .gid }}
  capabilities:
    drop:
      - ALL
{{- end }}

{{/*
Validate that a required numeric Helm value is an unquoted positive integer.
Expects a dict with "name" (values path for error messages) and "value".
*/}}
{{- define "dc-website.validatePositiveInt" -}}
{{- $raw := .value -}}
{{- if kindIs "invalid" $raw -}}
  {{- fail (printf "Missing: %s" .name) -}}
{{- end -}}
{{- if not (or (kindIs "int" $raw) (kindIs "int64" $raw) (kindIs "float64" $raw)) -}}
  {{- fail (printf "Invalid %s %#v: must be an unquoted positive integer" .name $raw) -}}
{{- end -}}
{{- if kindIs "float64" $raw -}}
  {{- if not (and (gt $raw -9223372036854775808.0) (lt $raw 9223372036854775808.0)) -}}
    {{- fail (printf "Invalid %s %v: must be a positive integer" .name $raw) -}}
  {{- end -}}
{{- end -}}
{{- $n := int64 $raw -}}
{{- if kindIs "float64" $raw -}}
  {{- if ne (float64 $n) $raw -}}
    {{- fail (printf "Invalid %s %v: must be a positive integer" .name $raw) -}}
  {{- end -}}
{{- end -}}
{{- if le $n 0 -}}
  {{- fail (printf "Invalid %s %d: must be a positive integer" .name $n) -}}
{{- end -}}
{{- end }}

{{/*
Compute DAILY_TOKEN_BUDGET_PER_INSTANCE for each Discover pod by splitting the
environment-wide daily Gemini token budget evenly across all pods in all
deployed clusters (agentic.replicas * agentic.clusterCount), using integer floor
division so the sum across all pods never exceeds the environment cap.
Returns a plain integer string (not scientific notation).
*/}}
{{- define "dc-website.discoverDailyTokenBudgetPerInstance" -}}
{{- include "dc-website.validatePositiveInt" (dict "name" "agentic.discover.dailyTokenBudget" "value" .Values.agentic.discover.dailyTokenBudget) -}}
{{- include "dc-website.validatePositiveInt" (dict "name" "agentic.replicas" "value" .Values.agentic.replicas) -}}
{{- include "dc-website.validatePositiveInt" (dict "name" "agentic.clusterCount" "value" .Values.agentic.clusterCount) -}}
{{- $budget := int64 .Values.agentic.discover.dailyTokenBudget -}}
{{- $replicas := int64 .Values.agentic.replicas -}}
{{- $clusters := int64 .Values.agentic.clusterCount -}}
{{- $totalInstances := mul $replicas $clusters -}}
{{- if or (le $totalInstances 0) (ne (div $totalInstances $replicas) $clusters) -}}
  {{- fail (printf "Invalid agentic instance count (%d replicas * %d clusters): overflow" $replicas $clusters) -}}
{{- end -}}
{{- if lt $budget $totalInstances -}}
  {{- fail (printf "Invalid agentic.discover.dailyTokenBudget %d: must be >= total instances (%d = %d replicas * %d clusters)" $budget $totalInstances $replicas $clusters) -}}
{{- end -}}
{{- printf "%d" (div $budget $totalInstances) -}}
{{- end }}
