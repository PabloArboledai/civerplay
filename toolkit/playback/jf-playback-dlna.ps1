# Sonda DLNA de reproduccion REAL (corre EN ASUS, LAN a Lenovo :8096).
# Sin contrasenas ni tokens: DLNA no pide auth de usuario Jellyfin.
# Por cada titulo: Search DLNA -> <res> URL + protocolInfo (DLNA.ORG_CI:
# 0=directo, 1=transcodificado) -> Range GET 1 MB con TTFB real.
$ErrorActionPreference = 'Continue'
$base = 'http://192.168.1.86:8096'
$sid = '7752a01bf622422ca345a4e9c6fc4ceb'
$control = "$base/dlna/$sid/contentdirectory/control"
$outJson = "$env:TEMP\jf-dlna-results.json"
$log = "$env:TEMP\jf-dlna-out.txt"
function Log($m){ $t = Get-Date -Format 'HH:mm:ss'; "$t $m" | Tee-Object -FilePath $log -Append | Out-String | Write-Host }
function Esc($s){ return [System.Security.SecurityElement]::Escape($s) }
function DlnaSearch($substr, $count=20){
  $crit = "dc:title contains `" + $substr + "`"
  $body = @'
<?xml version="1.0" encoding="utf-8"?>
<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:Search xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1"><ContainerID>0</ContainerID><SearchCriteria>CRIT</SearchCriteria><Filter>dc:title,dc:date,res,res@protocolInfo,res@duration,upnp:class</Filter><StartingIndex>0</StartingIndex><RequestedCount>COUNT</RequestedCount><SortCriteria></SortCriteria></u:Search></s:Body></s:Envelope>
'@
  $body = $body.Replace('CRIT', (Esc "dc:title contains `"$substr`"")).Replace('COUNT', $count)
  $f = "$env:TEMP\jf-dlna-req.xml"
  [System.IO.File]::WriteAllText($f, $body, (New-Object System.Text.UTF8Encoding($false)))
  $raw = & curl.exe -s -w "`nHTTP=%{http_code}" -X POST $control -H 'Content-Type: text/xml; charset="utf-8"' -H 'SOAPACTION: "urn:schemas-upnp-org:service:ContentDirectory:1#Search"' --data-binary "@$f" --max-time 60
  $http = ($raw | Select-Object -Last 1) -replace 'HTTP=',''
  $xmlText = ($raw | Select-Object -SkipLast 1 | Out-String)
  return @{ http=$http; xml=$xmlText }
}
$picks = @(
  @{ n=1;  mount='cloud_movies_nubeplay7'; name='A Good Day to Die Hard'; year=2013; poster=$true;  sub='A Good Day to Die Hard' },
  @{ n=2;  mount='cloud_movies_nubeplay7'; name='Ace Ventura: Pet Detective'; year=1994; poster=$true; sub='Ace Ventura' },
  @{ n=3;  mount='cloud_movies_nubeplay7'; name='✠ 02.-Star Treck Ii La Ira De Khan ✔ (1982)'; year=1982; poster=$false; sub='Star Treck' },
  @{ n=4;  mount='cloud_movies_nubeplay7'; name='Sangre En La Noche (1970)'; year=1970; poster=$false; sub='Sangre En La Noche' },
  @{ n=5;  mount='cloud_movies_calamaro'; name='2 Fast 2 Furious'; year=2003; poster=$true;  sub='2 Fast 2 Furious' },
  @{ n=6;  mount='cloud_movies_calamaro'; name='Mini espías 3-D - Pelicula - Cuevana 3 (2003)'; year=2003; poster=$false; sub='Mini esp' },
  @{ n=7;  mount='cloud_movies_calamaro'; name='Camino Hacia El Terror 3 Camino Sangriento 3 Pelicula Completa Españ Ol( 240 P) (2024)'; year=2024; poster=$false; sub='Camino Hacia El Terror 3' },
  @{ n=8;  mount='cloud_movies_fer'; name='Alien'; year=1979; poster=$true;  sub='Alien' },
  @{ n=9;  mount='cloud_movies_fer'; name='01 Cazafantasmas 1 ✔ (1984)'; year=1984; poster=$false; sub='Cazafantasmas 1' },
  @{ n=10; mount='cloud_movies_fer'; name='009 Re Cyborg (doblaje latino) MP4 480p (2020)'; year=2020; poster=$false; sub='009 Re Cyborg' }
)
$results = @()
foreach ($p in $picks) {
  $r = [ordered]@{ n=$p.n; mount=$p.mount; name=$p.name; year=$p.year; poster=$p.poster }
  Log "=== #$($p.n) [$($p.mount)] $($p.name) ($($p.year))"
  try {
    $s = DlnaSearch $p.sub 20
    $r.dlna_search_http = $s.http
    if ($s.http -ne '200') { $r.dlna_error = ($s.xml.Substring(0,[Math]::Min(200,$s.xml.Length))); Log "  SEARCH http=$($s.http)"; $r.verdict='NO'; $r.mode='FALLO'; $results += [pscustomobject]$r; continue }
    [xml]$env1 = $s.xml
    $resultXml = $env1.Envelope.Body.SearchResponse.Result
    [xml]$did = "<root>$resultXml</root>"
    $items = @($did.root.DIDL_Lite.item)
    $r.dlna_matches = $items.Count
    Log "  SEARCH matches=$($items.Count)"
    $exact = $null
    foreach ($it in $items) { if ($it.title -eq $p.name) { $exact = $it; break } }
    if (-not $exact -and $items.Count -gt 0) {
      # sin titulo exacto: toma el primero cuyo titulo empiece por el substring
      foreach ($it in $items) { if ($it.title -like "*$($p.sub)*") { $exact = $it; break } }
    }
    if (-not $exact) { $r.dlna_error = 'sin coincidencia exacta por titulo'; $r.dlna_titles = @($items | ForEach-Object { $_.title }) -join ' | '; Log "  NO-MATCH titles=$($r.dlna_titles)"; $r.verdict='NO'; $r.mode='FALLO'; $results += [pscustomobject]$r; continue }
    $res = $exact.res
    if ($res -is [array]) { $res = $res[0] }
    $r.dlna_title = $exact.title
    $r.dlna_url = $res.'#text'
    $r.dlna_protocol = $res.protocolInfo
    $r.dlna_duration = $res.duration
    $r.dlna_size = $res.size
    if ($r.dlna_protocol -match 'DLNA\.ORG_CI=(\d)') { $r.dlna_ci = $Matches[1] }
    Log "  FOUND title=$($r.dlna_title) proto=$($r.dlna_protocol) dur=$($r.dlna_duration) size=$($r.dlna_size)"
    # Stream: Range 1 MB de la URL DLNA
    $sw = [Diagnostics.Stopwatch]::StartNew()
    try {
      $st = & curl.exe -s -o NUL -w "HTTP=%{http_code} TTFB=%{time_starttransfer} TOTAL=%{time_total} BYTES=%{size_download}" "$($r.dlna_url)" -H "Range: bytes=0-1048575" --max-time 300
      Log "  STREAM $st"
      $m = [regex]::Match($st, 'HTTP=(\d+) TTFB=([\d.]+) TOTAL=([\d.]+) BYTES=(\d+)')
      if ($m.Success) {
        $r.stream_http = $m.Groups[1].Value; $r.stream_ttfb_s = [double]$m.Groups[2].Value
        $r.stream_total_s = [double]$m.Groups[3].Value; $r.stream_bytes = [int64]$m.Groups[4].Value
        if ($r.stream_total_s -gt 0) { $r.stream_mbps = [math]::Round(($r.stream_bytes*8/1e6)/$r.stream_total_s,2) }
      } else { $r.stream_raw = $st }
    } catch { $r.stream_http='ERR'; $r.stream_error=$_.Exception.Message; Log "  STREAM_ERROR $($_.Exception.Message)" }
    if ($r.stream_http -in @('200','206') -and $r.stream_bytes -gt 0) {
      $r.verdict='SI'
      $r.mode = if ($r.dlna_ci -eq '1') { 'TRANSCODE-DLNA' } else { 'DIRECTO' }
    } else { $r.verdict='NO'; $r.mode='FALLO' }
  } catch { $r.dlna_error = $_.Exception.Message; Log "  ERROR $($_.Exception.Message)"; $r.verdict='NO'; $r.mode='FALLO' }
  Log "  VEREDICTO=$($r.verdict) MODO=$($r.mode)"
  $results += [pscustomobject]$r
}
$results | ConvertTo-Json -Depth 6 | Set-Content $outJson -Encoding UTF8
$ok = ($results | Where-Object { $_.verdict -eq 'SI' }).Count
Log "DONE OK=$ok/10"
