param([string]$Sdk = $env:ANDROID_HOME)
$ErrorActionPreference = "Stop"
$cache = [IO.Path]::GetFullPath("$PSScriptRoot\..\build\mobile")
$dist = [IO.Path]::GetFullPath("$PSScriptRoot\..\dist")
$work = Join-Path $cache "apk"
$sign = Join-Path $PSScriptRoot ".signing"
New-Item -ItemType Directory -Force $cache,$work,$dist,$sign | Out-Null
function Invoke-Step([string]$Program, [string[]]$Arguments) {
    & $Program @Arguments
    if ($LASTEXITCODE) { throw "$Program failed with exit code $LASTEXITCODE" }
}
if ($Sdk) {
    $tools="$Sdk\build-tools\35.0.0"
    $platform="$Sdk\platforms\android-35\android.jar"
} else {
    $tools="$cache\android-15"
    $platform="$cache\android-35\android.jar"
    $archives=@{
        'build-tools_r35_windows'='5753C679A1B90BCF6FBC9945A2CE39DFB9E74F1DF0831A1E1866AE5B594326F0'
        'platform-35_r02'='0988CACAD01B38A18A47BAC14A0695F246BC76C1B06C0EEB8EB0DC825AB0C8E0'
    }
    foreach ($name in $archives.Keys) {
        $test = if ($name.StartsWith('build')) { "$tools\aapt2.exe" } else { $platform }
        if (-not (Test-Path -LiteralPath $test)) {
            Invoke-Step 'curl.exe' @('--ssl-revoke-best-effort','-fsSL','--retry','2','-o',"$cache\$name.zip","https://dl.google.com/android/repository/$name.zip")
            if ((Get-FileHash -LiteralPath "$cache\$name.zip").Hash -ne $archives[$name]) { throw "SDK checksum failed: $name" }
            Invoke-Step 'tar.exe' @('-C',$cache,'-xf',"$cache\$name.zip")
        }
    }
}
$deps = @{
    'org/bouncycastle/bcprov-jdk18on/1.87/bcprov-jdk18on-1.87'='12D2D3DD82A9EC15E92EC7C7943EE64F6097C6DC12C07E984F1693B77565B9AA'
    'org/bouncycastle/bcutil-jdk18on/1.87/bcutil-jdk18on-1.87'='AF46DD381553FDC466CD0C18F8BF2144C7DBCB7337EEE3E16CAB15E96613DDF0'
    'org/bouncycastle/bctls-jdk18on/1.87/bctls-jdk18on-1.87'='63319E1721859D4C97B11489457AAE7823A4F88D70E49AC92058EBAE04183EC7'
    'cafe/cryptography/curve25519-elisabeth/0.1.0/curve25519-elisabeth-0.1.0'='E3D07E0138B49C5C48AC89AD4F6828AF74C4CD70ABE495D7515E7C6A0227184C'
}
$jars = foreach ($dep in $deps.Keys) {
    $file = "$cache\$($dep.Split('/')[-1]).jar"
    if (-not (Test-Path -LiteralPath $file)) {
        Invoke-Step 'curl.exe' @('-fsSL','--retry','2','-o',$file,"https://repo.maven.apache.org/maven2/$dep.jar")
    }
    if ((Get-FileHash -LiteralPath $file).Hash -ne $deps[$dep]) { throw "Dependency checksum failed: $file" }
    $file
}
$main = "$PSScriptRoot\app\src\main"
$gen = "$work\gen"
$classes = "$work\classes"
New-Item -ItemType Directory -Force $gen,$classes | Out-Null
Invoke-Step "$tools\aapt2.exe" @('compile','--dir',"$main\res",'-o',"$work\res.zip")
Invoke-Step "$tools\aapt2.exe" @('link','-o',"$work\base.apk",'-I',$platform,'--manifest',"$main\AndroidManifest.xml",'--java',$gen,'-A',"$main\assets","$work\res.zip")
$source=(Get-ChildItem "$main\java",$gen -Filter *.java -File -Recurse).FullName
Invoke-Step 'javac' (@('-encoding','UTF-8','--release','8','-cp',(($jars+@($platform)) -join ';'),'-d',$classes)+$source)
Invoke-Step 'jar' @('cf',"$work\app.jar",'-C',$classes,'.')
Invoke-Step 'java' (@('-Xmx1024m','-cp',"$tools\lib\d8.jar",'com.android.tools.r8.D8','--release','--min-api','26','--lib',$platform,'--output',"$work\dex.zip","$work\app.jar")+$jars)
Invoke-Step 'tar.exe' @('-C',$work,'-xf',"$work\dex.zip")
foreach ($dex in (tar.exe -tf "$work\dex.zip")) {
    if ($dex -match '^classes[0-9]*\.dex$') {
        Invoke-Step 'jar' @('uf',"$work\base.apk",'-C',$work,$dex)
    }
}
Invoke-Step "$tools\zipalign.exe" @('-f','4',"$work\base.apk","$work\aligned.apk")
$keystore="$sign\SunnyDesk.p12"
$credential="$sign\password.xml"
if (-not (Test-Path -LiteralPath $keystore)) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = ConvertTo-SecureString ([Convert]::ToBase64String($bytes)) -AsPlainText -Force
    $password | Export-Clixml -LiteralPath $credential
}
$secret=Import-Clixml -LiteralPath $credential
$env:SUNNY_PASS=[Net.NetworkCredential]::new('', $secret).Password
try {
    if (-not (Test-Path -LiteralPath $keystore)) {
        Invoke-Step 'keytool' @('-genkeypair','-storetype','PKCS12','-keystore',$keystore,'-alias','sunnydesk','-storepass:env','SUNNY_PASS','-dname','CN=SunnyDesk Local Android','-keyalg','RSA','-keysize','3072','-validity','10000')
    }
    $apk="$dist\SunnyDesk-Android.apk"
    Invoke-Step 'java' @('-jar',"$tools\lib\apksigner.jar",'sign','--ks',$keystore,'--ks-pass','env:SUNNY_PASS','--v4-signing-enabled','false','--out',$apk,"$work\aligned.apk")
    Invoke-Step 'java' @('-jar',"$tools\lib\apksigner.jar",'verify','--verbose',$apk)
    Get-Item $apk | Select-Object FullName,Length
} finally {
    Remove-Item Env:SUNNY_PASS -ErrorAction SilentlyContinue
}
