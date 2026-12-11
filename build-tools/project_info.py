"""Bounded, framework-independent project and Android artifact discovery."""
import json, os, re, hashlib
from pathlib import Path

NAME = re.compile(r'[A-Za-z0-9_.-]{1,160}\Z')
ARTIFACT = re.compile(r'[A-Za-z0-9_.-]+\.(?:apk|aab)\Z', re.I)
SKIP = {'.git','.gradle','.dart_tool','.idea','node_modules','vendor','Library','Temp','obj','Pods','.venv','venv','.cache'}
MAX_FILE = 1024**3


def marker(p):
    return not p.is_symlink() and p.is_file()


def framework(p):
    if marker(p/'pubspec.yaml'):
        return 'Flutter'
    manifest=p/'package.json'
    if marker(manifest):
        try:
            if manifest.stat().st_size <= 512*1024:
                data=json.loads(manifest.read_text())
                deps=set(data.get('dependencies',{})) | set(data.get('devDependencies',{}))
                if 'expo' in deps: return 'Expo'
                if 'react-native' in deps: return 'React Native'
                if '@capacitor/core' in deps: return 'Ionic / Capacitor'
        except (OSError,ValueError,TypeError,AttributeError): pass
    if any(marker(p/x) for x in ('capacitor.config.ts','capacitor.config.json','capacitor.config.js')):
        return 'Ionic / Capacitor'
    if marker(p/'ProjectSettings/ProjectVersion.txt'):
        return 'Unity'
    for f in list(p.glob('*.csproj'))[:40]:
        try:
            if marker(f) and f.stat().st_size <= 512*1024:
                if re.search(r'<UseMaui>\s*true\s*</UseMaui>|net[\d.]+-android',f.read_text(),re.I): return '.NET / MAUI'
        except (OSError,UnicodeError): pass
    if any(marker(p/x) for x in ('gradlew','build.gradle','build.gradle.kts','settings.gradle','settings.gradle.kts','android/gradlew','android/build.gradle','android/build.gradle.kts')):
        return 'Android / Gradle'
    return 'Other'


def artifact_id(relative):
    return hashlib.sha256(relative.encode()).hexdigest()[:32]


def artifact_location(relative):
    parts=Path(relative).parts
    if not parts or not ARTIFACT.fullmatch(parts[-1]): return False
    if len(parts)==1 or parts[0].lower() in {'artifacts','output','outputs','dist','builds'}: return True
    dirs=[p.lower() for p in parts[:-1]]
    # Gradle/Flutter output directories, .NET bin, Unity exported builds.
    return any(dirs[i:i+2]==['build','outputs'] for i in range(len(dirs)-1)) or ('build' in dirs and 'outputs' in dirs) or 'bin' in dirs or dirs[0]=='build'


def artifact_paths(project):
    """Never traverse directory symlinks; cap walk work and output size."""
    count=0; found=0
    for root, dirs, files in os.walk(project,followlinks=False):
        here=Path(root); depth=len(here.relative_to(project).parts)
        dirs[:]=sorted(d for d in dirs if d not in SKIP and not d.startswith('.') and not (here/d).is_symlink()) if depth<12 else []
        count+=1
        if count>12000: break
        for name in sorted(files):
            if not ARTIFACT.fullmatch(name): continue
            f=here/name; rel=f.relative_to(project).as_posix()
            if not artifact_location(rel) or f.is_symlink(): continue
            try:
                if f.is_file() and f.stat().st_size <= MAX_FILE:
                    yield rel
                    found+=1
                    if found>=250: return
            except OSError: continue
