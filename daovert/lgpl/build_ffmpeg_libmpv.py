import os
import subprocess
from pathlib import Path

BUILD_DIR = Path.home() / "daovert-build"
OUT_DIR = Path.home() / "daovert-output"
WORK = Path("/kaggle/working") if Path("/kaggle/working").exists() else OUT_DIR
NDK_DIR = BUILD_DIR / "android-ndk-r27c"
NDK_ZIP = BUILD_DIR / "android-ndk-r27c-linux.zip"


def run(cmd: str, cwd: Path | None = None, env: dict | None = None) -> None:
    print(f"\n>>> {cmd}", flush=True)
    subprocess.run(cmd, shell=True, check=True, cwd=cwd, env=env)


def main() -> None:
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Install system build dependencies (only when running as root, e.g. Kaggle)
    if os.geteuid() == 0:
        run(
            "apt-get update -qq && apt-get install -y -qq "
            "build-essential cmake ninja-build meson pkg-config yasm nasm "
            "autoconf automake libtool git wget unzip zip"
        )

    # 2. Download Android NDK r27c (16KB page size ready)
    if not NDK_DIR.exists():
        run(f"wget -q https://dl.google.com/android/repository/android-ndk-r27c-linux.zip -O {NDK_ZIP}")
        run(f"unzip -q {NDK_ZIP} -d {BUILD_DIR}")
        NDK_ZIP.unlink(missing_ok=True)

    toolchain = NDK_DIR / "toolchains/llvm/prebuilt/linux-x86_64"
    cc = f"{toolchain}/bin/aarch64-linux-android29-clang"
    cxx = f"{toolchain}/bin/aarch64-linux-android29-clang++"
    ar = f"{toolchain}/bin/llvm-ar"
    ranlib = f"{toolchain}/bin/llvm-ranlib"
    strip = f"{toolchain}/bin/llvm-strip"
    readelf = f"{toolchain}/bin/llvm-readelf"
    sysroot = f"{toolchain}/sysroot"

    prefix = BUILD_DIR / "prefix-arm64"
    prefix.mkdir(parents=True, exist_ok=True)

    cross_file = BUILD_DIR / "android-arm64.txt"
    cross_file.write_text(
        f"""[binaries]
c = '{cc}'
cpp = '{cxx}'
ar = '{ar}'
strip = '{strip}'
pkg-config = 'pkg-config'

[host_machine]
system = 'android'
cpu_family = 'aarch64'
cpu = 'aarch64'
endian = 'little'
"""
    )

    meson_env = os.environ.copy()
    meson_env["PKG_CONFIG_PATH"] = str(prefix / "lib" / "pkgconfig")

    # 2b. Build libopenh264 (static, BSD-2-Clause, LGPL-compatible H.264 fallback)
    # libx264 & libx265 (GPL) are intentionally excluded so FFmpeg + libmpv build as LGPL-2.1+.
    openh264_dir = BUILD_DIR / "openh264"
    openh264_build = BUILD_DIR / "openh264-build-arm64"
    if not openh264_dir.exists():
        run(f"git clone --depth 1 --branch v2.5.0 https://github.com/cisco/openh264.git {openh264_dir}")
    reconf_openh264 = "--reconfigure " if (openh264_build / "build.ninja").exists() else ""
    run(
        f"meson setup {reconf_openh264}{openh264_build} {openh264_dir} "
        f"--cross-file {cross_file} --prefix={prefix} "
        f"--default-library=static -Dtests=disabled",
        env=meson_env,
    )
    run(f"ninja -C {openh264_build} install", env=meson_env)
    openh264_pc = prefix / "lib" / "pkgconfig" / "openh264.pc"
    if openh264_pc.exists():
        pc_text = openh264_pc.read_text()
        pc_text = pc_text.replace("-lstdc++", "-lc++_shared")
        if "-lc++_shared" not in pc_text:
            pc_text = pc_text.replace(" -lc++", " -lc++_shared")
        if "-lc++_shared" not in pc_text:
            pc_text += "\nLibs.private: -lc++_shared -lm\n"
        openh264_pc.write_text(pc_text)

    # 2c. Build libogg, libvorbis, libopus, libwebp (static via CMake, BSD-3-Clause)
    def build_cmake_dep(name: str, url: str, tag: str, extra_opts: str = "") -> None:
        src = BUILD_DIR / name
        bld = BUILD_DIR / f"{name}-build-arm64"
        if not src.exists():
            run(f"git clone --depth 1 --branch {tag} {url} {src}")
        bld.mkdir(parents=True, exist_ok=True)
        run(
            f"cmake {src} -B {bld} -G Ninja "
            f"-DCMAKE_TOOLCHAIN_FILE={NDK_DIR}/build/cmake/android.toolchain.cmake "
            f"-DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-29 "
            f"-DCMAKE_INSTALL_PREFIX={prefix} -DCMAKE_PREFIX_PATH={prefix} "
            f"-DBUILD_SHARED_LIBS=OFF -DCMAKE_POSITION_INDEPENDENT_CODE=ON {extra_opts}"
        )
        run(f"ninja -C {bld} install")

    build_cmake_dep("libogg", "https://github.com/xiph/ogg.git", "v1.3.5")
    build_cmake_dep(
        "libvorbis",
        "https://github.com/xiph/vorbis.git",
        "v1.3.7",
        f"-DOGG_INCLUDE_DIR={prefix}/include -DOGG_LIBRARY={prefix}/lib/libogg.a",
    )
    build_cmake_dep(
        "libopus",
        "https://github.com/xiph/opus.git",
        "v1.5.2",
        "-DOPUS_BUILD_PROGRAMS=OFF -DOPUS_BUILD_TESTING=OFF",
    )
    build_cmake_dep(
        "libwebp",
        "https://chromium.googlesource.com/webm/libwebp",
        "v1.4.0",
        "-DWEBP_BUILD_ANIM_UTILS=OFF -DWEBP_BUILD_CWEBP=OFF -DWEBP_BUILD_DWEBP=OFF "
        "-DWEBP_BUILD_GIF2WEBP=OFF -DWEBP_BUILD_IMG2WEBP=OFF -DWEBP_BUILD_VWEBP=OFF "
        "-DWEBP_BUILD_WEBPINFO=OFF -DWEBP_BUILD_WEBPMUX=ON -DWEBP_BUILD_EXTRAS=OFF",
    )
    pc_dir = prefix / "lib" / "pkgconfig"
    pc_dir.mkdir(parents=True, exist_ok=True)
    (pc_dir / "ogg.pc").write_text(
        f"prefix={prefix}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"
        f"Name: ogg\nDescription: ogg\nVersion: 1.3.5\nLibs: -L${{libdir}} -logg\nCflags: -I${{includedir}}\n"
    )
    (pc_dir / "vorbis.pc").write_text(
        f"prefix={prefix}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"
        f"Name: vorbis\nDescription: vorbis\nVersion: 1.3.7\n"
        f"Libs: -L${{libdir}} -lvorbis -logg -lm\nCflags: -I${{includedir}}\n"
    )
    (pc_dir / "vorbisenc.pc").write_text(
        f"prefix={prefix}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"
        f"Name: vorbisenc\nDescription: vorbisenc\nVersion: 1.3.7\n"
        f"Libs: -L${{libdir}} -lvorbisenc -lvorbis -logg -lm\nCflags: -I${{includedir}}\n"
    )
    (pc_dir / "libwebp.pc").write_text(
        f"prefix={prefix}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"
        f"Name: libwebp\nDescription: libwebp\nVersion: 1.4.0\n"
        f"Libs: -L${{libdir}} -lwebp -lsharpyuv -lm\nCflags: -I${{includedir}}\n"
    )
    (pc_dir / "libwebpmux.pc").write_text(
        f"prefix={prefix}\nlibdir=${{prefix}}/lib\nincludedir=${{prefix}}/include\n\n"
        f"Name: libwebpmux\nDescription: libwebpmux\nVersion: 1.4.0\n"
        f"Libs: -L${{libdir}} -lwebpmux -lwebp -lsharpyuv -lm\nCflags: -I${{includedir}}\n"
    )

    # 2d. Build libvpx (static, BSD-3-Clause)
    vpx_dir = BUILD_DIR / "libvpx"
    if not vpx_dir.exists():
        run(f"git clone --depth 1 --branch v1.14.1 https://chromium.googlesource.com/webm/libvpx {vpx_dir}")
    vpx_env = os.environ.copy()
    vpx_env["CC"] = cc
    vpx_env["CXX"] = cxx
    vpx_env["AR"] = ar
    vpx_env["LD"] = cc
    vpx_env["STRIP"] = strip
    vpx_env["AS"] = cc
    run(
        f"./configure --prefix={prefix} --target=arm64-android-gcc "
        f"--enable-static --disable-shared --enable-pic "
        f"--disable-examples --disable-tools --disable-docs --disable-unit-tests",
        cwd=vpx_dir,
        env=vpx_env,
    )
    run("make -j$(nproc) && make install", cwd=vpx_dir, env=vpx_env)

    # 2e. Build libmp3lame (static, LGPL-2.0-or-later)
    lame_dir = BUILD_DIR / "lame-3.100"
    if not lame_dir.exists():
        lame_tar = BUILD_DIR / "lame-3.100.tar.gz"
        run(f"wget -q https://downloads.sourceforge.net/project/lame/lame/3.100/lame-3.100.tar.gz -O {lame_tar}")
        run(f"tar -xzf {lame_tar} -C {BUILD_DIR}")
        lame_tar.unlink(missing_ok=True)
    lame_env = os.environ.copy()
    lame_env["CC"] = cc
    lame_env["AR"] = ar
    lame_env["RANLIB"] = ranlib
    lame_env["STRIP"] = strip
    lame_env["CFLAGS"] = f"-fPIC --sysroot={sysroot}"
    run(
        f"./configure --prefix={prefix} --host=aarch64-linux-android "
        f"--enable-static --disable-shared --with-pic --disable-frontend",
        cwd=lame_dir,
        env=lame_env,
    )
    run("make -j$(nproc) && make install", cwd=lame_dir, env=lame_env)

    # 3. Build FFmpeg 7.1 in LGPL-2.1-or-later mode (shared libs + ffmpeg CLI binary, 16KB page size)
    # Without --enable-gpl / --enable-version3 / --enable-nonfree, FFmpeg is LGPL-2.1-or-later.
    ffmpeg_dir = BUILD_DIR / "ffmpeg-7.1"
    if not ffmpeg_dir.exists():
        run(f"git clone --depth 1 --branch n7.1 https://github.com/FFmpeg/FFmpeg.git {ffmpeg_dir}")

    # Fix FFmpeg 7.1 upstream bug in mediacodec_init_bsf: uninitialized `char str[128]`
    # triggers AVERROR_BSF_NOT_FOUND when width/height are 16-aligned and extract_extradata is used.
    mc_enc = ffmpeg_dir / "libavcodec" / "mediacodecenc.c"
    if mc_enc.exists():
        mc_src = mc_enc.read_text()
        if "char str[128];" in mc_src:
            mc_enc.write_text(mc_src.replace("char str[128];", "char str[128] = {0};", 1))

    ff_env = os.environ.copy()
    ff_env["PKG_CONFIG_PATH"] = str(prefix / "lib" / "pkgconfig")
    run(
        f"./configure "
        f"--prefix={prefix} "
        f"--target-os=android --arch=aarch64 --cpu=armv8-a "
        f"--enable-cross-compile --cc={cc} --cxx={cxx} --ar={ar} --ranlib={ranlib} --strip={strip} "
        f"--sysroot={sysroot} "
        f"--enable-libopenh264 "
        f"--enable-libvpx --enable-libopus --enable-libmp3lame --enable-libvorbis --enable-libwebp "
        f"--pkg-config-flags='--static' "
        f"--enable-shared --disable-static --enable-pic "
        f"--enable-ffmpeg --disable-ffplay --disable-ffprobe --disable-doc "
        f"--enable-mediacodec --enable-jni "
        f"--extra-cflags='-I{prefix}/include' "
        f"--extra-ldflags='-L{prefix}/lib -Wl,-z,max-page-size=16384'",
        cwd=ffmpeg_dir,
        env=ff_env,
    )
    # Set $ORIGIN RUNPATH explicitly in ffbuild/config.mak:
    # - LDEXEFLAGS is expanded once by GNU Make -> '$$ORIGIN' emits '$ORIGIN'
    # - LDSOFLAGS is expanded twice inside ffbuild/library.mak's $(eval ...) ->
    #   '$$$$ORIGIN' emits '$$ORIGIN' on pass 1 and '$ORIGIN' on pass 2 (never RIGIN).
    config_mak = ffmpeg_dir / "ffbuild" / "config.mak"
    if config_mak.exists():
        mak_lines = []
        for line in config_mak.read_text().splitlines():
            if line.startswith("LDEXEFLAGS="):
                line = f"{line} -Wl,-rpath,'$$ORIGIN'"
            elif line.startswith("LDSOFLAGS="):
                line = f"{line} -Wl,-rpath,'$$$$ORIGIN'"
            mak_lines.append(line)
        config_mak.write_text("\n".join(mak_lines) + "\n")
    run("rm -f ffmpeg ffmpeg_g lib*/*.so lib*/*.so.*", cwd=ffmpeg_dir, env=ff_env)
    run("make -j$(nproc) && make install", cwd=ffmpeg_dir, env=ff_env)

    # 3a. Build libffmpeg_inproc.so (exports ffmpeg_main for in-process JNI + MediaCodec)
    run(
        f"{cc} -fPIC -Dmain=ffmpeg_main -I. -I{prefix}/include --sysroot={sysroot} "
        f"-c fftools/ffmpeg.c -o fftools/ffmpeg_inproc.o",
        cwd=ffmpeg_dir,
        env=ff_env,
    )
    run(
        f"{cc} -shared -Wl,-z,max-page-size=16384 -Wl,-rpath,\\$ORIGIN "
        f"fftools/ffmpeg_inproc.o "
        f"$(ls fftools/*.o | grep -vE 'fftools/(ffmpeg|ffmpeg_inproc)\\.o$') "
        f"-L{prefix}/lib -lavdevice -lavfilter -lavformat -lavcodec -lswresample -lswscale -lavutil -lm "
        f"-o {prefix}/lib/libffmpeg_inproc.so",
        cwd=ffmpeg_dir,
        env=ff_env,
    )

    # 3b. Build libplacebo (required by mpv v0.39.0, LGPL-2.1-or-later)
    placebo_dir = BUILD_DIR / "libplacebo"
    if not placebo_dir.exists():
        run(f"git clone --depth 1 --recursive --branch v7.349.0 https://code.videolan.org/videolan/libplacebo.git {placebo_dir}")

    placebo_build = BUILD_DIR / "placebo-build-arm64"
    reconf_placebo = "--reconfigure " if (placebo_build / "build.ninja").exists() else ""
    run(
        f"meson setup {reconf_placebo}{placebo_build} {placebo_dir} "
        f"--cross-file {cross_file} --prefix={prefix} "
        f"--default-library=static -Dopengl=enabled -Dvulkan=disabled -Dshaderc=disabled -Ddemos=false",
        env=meson_env,
    )
    run(f"ninja -C {placebo_build} install", env=meson_env)

    # 3c. Build libass stack (freetype2 -> fribidi -> harfbuzz -> libass)
    def build_meson_dep(name: str, url: str, tag: str, opts: str = "") -> None:
        src = BUILD_DIR / name
        bld = BUILD_DIR / f"{name}-build-arm64"
        if not src.exists():
            run(f"git clone --depth 1 --branch {tag} {url} {src}")
        if not (bld / "build.ninja").exists():
            run(
                f"meson setup {bld} {src} --cross-file {cross_file} --prefix={prefix} "
                f"--default-library=static {opts}",
                env=meson_env,
            )
        run(f"ninja -C {bld} install", env=meson_env)

    build_meson_dep("freetype", "https://gitlab.freedesktop.org/freetype/freetype.git", "VER-2-13-3", "-Dharfbuzz=disabled -Dpng=disabled -Dzlib=system -Dbzip2=disabled -Dbrotli=disabled")
    build_meson_dep("fribidi", "https://github.com/fribidi/fribidi.git", "v1.0.15", "-Ddocs=false -Dtests=false")
    build_meson_dep("harfbuzz", "https://github.com/harfbuzz/harfbuzz.git", "10.1.0", "-Dfreetype=enabled -Dglib=disabled -Dgobject=disabled -Dcairo=disabled -Dicu=disabled -Dtests=disabled -Ddocs=disabled")
    build_meson_dep("libass", "https://github.com/libass/libass.git", "0.17.3", "-Dfontconfig=disabled -Ddirectwrite=disabled -Dcoretext=disabled -Dasm=disabled -Drequire-system-font-provider=false")

    # 4. Build libmpv v0.39.0 in LGPL-2.1-or-later mode (-Dgpl=false) against FFmpeg 7.1
    mpv_dir = BUILD_DIR / "mpv"
    if not mpv_dir.exists():
        run(f"git clone --depth 1 --branch v0.39.0 https://github.com/mpv-player/mpv.git {mpv_dir}")

    jni_c = mpv_dir / "misc" / "jni.c"
    if jni_c.exists():
        jni_src = jni_c.read_text()
        marker = '__attribute__((visibility("default"))) int av_jni_set_java_vm'
        if "av_jni_get_java_vm" not in jni_src:
            idx = jni_src.find(marker)
            if idx != -1:
                jni_src = jni_src[:idx]
            else:
                legacy_idx = jni_src.find("int av_jni_set_java_vm(void *vm, void *log_ctx)")
                if legacy_idx != -1:
                    jni_src = jni_src[:legacy_idx]
            jni_src += """
static void *g_mpv_jvm = 0;
__attribute__((visibility("default"))) int av_jni_set_java_vm(void *vm, void *log_ctx) { g_mpv_jvm = vm; return 0; }
__attribute__((visibility("default"))) void *av_jni_get_java_vm(void *log_ctx) { return g_mpv_jvm; }
__attribute__((visibility("default"))) int av_jni_set_android_app_ctx(void *app_ctx, void *log_ctx) { return 0; }
"""
            jni_c.write_text(jni_src)

    mpv_build = BUILD_DIR / "mpv-build-arm64"
    reconf_mpv = "--reconfigure " if (mpv_build / "build.ninja").exists() else ""
    run(
        f"meson setup {reconf_mpv}{mpv_build} {mpv_dir} "
        f"--cross-file {cross_file} "
        f"-Dgpl=false -Dlibmpv=true -Dcplayer=false -Dandroid-media-ndk=enabled "
        f"-Dc_link_args='-Wl,-z,max-page-size=16384 -Wl,-rpath,\\$ORIGIN -Wl,--no-as-needed -lc++_shared'",
        env=meson_env,
    )
    run(f"ninja -C {mpv_build}", env=meson_env)

    # 4b. Build libplayer.so (JNI wrapper for dev.jdtech.mpv.MPVLib) against our FFmpeg 7.1 + libmpv
    player_c = mpv_build / "libplayer.c"
    player_c.write_text(
        r"""#include <jni.h>
#include <locale.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#include <libavcodec/jni.h>
#include <client.h>

typedef struct {
    mpv_handle *mpv;
    jobject java_obj;
    jobject app_ctx;
    jobject surface_ref;
    pthread_t event_thread;
    int thread_started;
} MpvCtx;

static JavaVM *g_vm = NULL;
static pthread_mutex_t g_init_lock = PTHREAD_MUTEX_INITIALIZER;
static int g_ids_ready = 0;

static jclass g_cls_integer = NULL;
static jmethodID g_mid_integer_init = NULL;
static jclass g_cls_double = NULL;
static jmethodID g_mid_double_init = NULL;
static jclass g_cls_boolean = NULL;
static jmethodID g_mid_boolean_init = NULL;

static jmethodID g_mid_event_prop_long = NULL;
static jmethodID g_mid_event_prop_double = NULL;
static jmethodID g_mid_event_prop_bool = NULL;
static jmethodID g_mid_event_prop_str = NULL;
static jmethodID g_mid_event_prop_none = NULL;
static jmethodID g_mid_event = NULL;
static jmethodID g_mid_log_message = NULL;

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)reserved;
    g_vm = vm;
    return JNI_VERSION_1_6;
}

static int ensure_jni_ids(JNIEnv *env, jobject mpv_obj) {
    pthread_mutex_lock(&g_init_lock);
    if (!g_ids_ready) {
        jclass c_int = (*env)->FindClass(env, "java/lang/Integer");
        jclass c_dbl = (*env)->FindClass(env, "java/lang/Double");
        jclass c_bln = (*env)->FindClass(env, "java/lang/Boolean");
        jclass c_mpv = (*env)->GetObjectClass(env, mpv_obj);
        if (!c_int || !c_dbl || !c_bln || !c_mpv) {
            pthread_mutex_unlock(&g_init_lock);
            return -1;
        }
        g_cls_integer = (jclass)(*env)->NewGlobalRef(env, c_int);
        g_cls_double = (jclass)(*env)->NewGlobalRef(env, c_dbl);
        g_cls_boolean = (jclass)(*env)->NewGlobalRef(env, c_bln);
        (*env)->DeleteLocalRef(env, c_int);
        (*env)->DeleteLocalRef(env, c_dbl);
        (*env)->DeleteLocalRef(env, c_bln);

        g_mid_integer_init = (*env)->GetMethodID(env, g_cls_integer, "<init>", "(I)V");
        g_mid_double_init = (*env)->GetMethodID(env, g_cls_double, "<init>", "(D)V");
        g_mid_boolean_init = (*env)->GetMethodID(env, g_cls_boolean, "<init>", "(Z)V");

        g_mid_event_prop_long = (*env)->GetMethodID(env, c_mpv, "eventProperty", "(Ljava/lang/String;J)V");
        g_mid_event_prop_double = (*env)->GetMethodID(env, c_mpv, "eventProperty", "(Ljava/lang/String;D)V");
        g_mid_event_prop_bool = (*env)->GetMethodID(env, c_mpv, "eventProperty", "(Ljava/lang/String;Z)V");
        g_mid_event_prop_str = (*env)->GetMethodID(env, c_mpv, "eventProperty", "(Ljava/lang/String;Ljava/lang/String;)V");
        g_mid_event_prop_none = (*env)->GetMethodID(env, c_mpv, "eventProperty", "(Ljava/lang/String;)V");
        g_mid_event = (*env)->GetMethodID(env, c_mpv, "event", "(I)V");
        g_mid_log_message = (*env)->GetMethodID(env, c_mpv, "logMessage", "(Ljava/lang/String;ILjava/lang/String;)V");
        (*env)->DeleteLocalRef(env, c_mpv);

        if (g_mid_integer_init && g_mid_double_init && g_mid_boolean_init &&
            g_mid_event_prop_long && g_mid_event_prop_double && g_mid_event_prop_bool &&
            g_mid_event_prop_str && g_mid_event_prop_none && g_mid_event && g_mid_log_message) {
            g_ids_ready = 1;
        }
    }
    int ready = g_ids_ready;
    pthread_mutex_unlock(&g_init_lock);
    return ready ? 0 : -1;
}

static void clear_pending_exc(JNIEnv *env) {
    if ((*env)->ExceptionCheck(env)) {
        (*env)->ExceptionClear(env);
    }
}

static void *event_thread_fn(void *arg) {
    MpvCtx *ctx = (MpvCtx *)arg;
    JNIEnv *env = NULL;
    if (!g_vm || (*g_vm)->AttachCurrentThread(g_vm, &env, NULL) != JNI_OK || !env) {
        return NULL;
    }
    pthread_setname_np(pthread_self(), "mpv-event-loop");

    while (1) {
        mpv_event *ev = mpv_wait_event(ctx->mpv, -1.0);
        if (!ev || ev->event_id == MPV_EVENT_NONE) {
            continue;
        }
        if (ev->event_id == MPV_EVENT_LOG_MESSAGE && ev->data) {
            mpv_event_log_message *msg = (mpv_event_log_message *)ev->data;
            jstring jprefix = (*env)->NewStringUTF(env, msg->prefix ? msg->prefix : "");
            jstring jtext = (*env)->NewStringUTF(env, msg->text ? msg->text : "");
            if (jprefix && jtext) {
                (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_log_message, jprefix, (jint)msg->log_level, jtext);
            }
            clear_pending_exc(env);
            if (jprefix) (*env)->DeleteLocalRef(env, jprefix);
            if (jtext) (*env)->DeleteLocalRef(env, jtext);
            continue;
        }
        if (ev->event_id == MPV_EVENT_PROPERTY_CHANGE && ev->data) {
            mpv_event_property *prop = (mpv_event_property *)ev->data;
            jstring jname = (*env)->NewStringUTF(env, prop->name ? prop->name : "");
            if (jname) {
                switch (prop->format) {
                    case MPV_FORMAT_NONE:
                        (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event_prop_none, jname);
                        break;
                    case MPV_FORMAT_FLAG:
                        if (prop->data) {
                            jboolean b = (*(int *)prop->data) ? JNI_TRUE : JNI_FALSE;
                            (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event_prop_bool, jname, b);
                        }
                        break;
                    case MPV_FORMAT_INT64:
                        if (prop->data) {
                            jlong v = (jlong)(*(int64_t *)prop->data);
                            (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event_prop_long, jname, v);
                        }
                        break;
                    case MPV_FORMAT_DOUBLE:
                        if (prop->data) {
                            jdouble v = (jdouble)(*(double *)prop->data);
                            (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event_prop_double, jname, v);
                        }
                        break;
                    case MPV_FORMAT_STRING:
                    case MPV_FORMAT_OSD_STRING:
                        if (prop->data) {
                            const char *s = *(const char **)prop->data;
                            jstring jval = (*env)->NewStringUTF(env, s ? s : "");
                            if (jval) {
                                (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event_prop_str, jname, jval);
                                (*env)->DeleteLocalRef(env, jval);
                            }
                        }
                        break;
                    default:
                        break;
                }
                clear_pending_exc(env);
                (*env)->DeleteLocalRef(env, jname);
            }
            continue;
        }

        (*env)->CallVoidMethod(env, ctx->java_obj, g_mid_event, (jint)ev->event_id);
        clear_pending_exc(env);
        if (ev->event_id == MPV_EVENT_SHUTDOWN) {
            break;
        }
    }

    (*g_vm)->DetachCurrentThread(g_vm);
    return NULL;
}

JNIEXPORT jlong JNICALL Java_dev_jdtech_mpv_MPVLib_nativeCreate(
        JNIEnv *env, jobject thiz, jobject instance, jobject context) {
    if (!g_vm) {
        (*env)->GetJavaVM(env, &g_vm);
    }
    jobject target = instance ? instance : thiz;
    if (ensure_jni_ids(env, target) != 0) {
        clear_pending_exc(env);
        return 0;
    }

    setlocale(LC_NUMERIC, "C");
    if (g_vm) {
        av_jni_set_java_vm(g_vm, NULL);
    }

    MpvCtx *ctx = (MpvCtx *)calloc(1, sizeof(MpvCtx));
    if (!ctx) {
        return 0;
    }
    ctx->java_obj = (*env)->NewGlobalRef(env, target);
    if (context) {
        ctx->app_ctx = (*env)->NewGlobalRef(env, context);
        av_jni_set_android_app_ctx(ctx->app_ctx, NULL);
    }
    ctx->mpv = mpv_create();
    if (!ctx->mpv) {
        if (ctx->app_ctx) {
            av_jni_set_android_app_ctx(NULL, NULL);
            (*env)->DeleteGlobalRef(env, ctx->app_ctx);
        }
        if (ctx->java_obj) (*env)->DeleteGlobalRef(env, ctx->java_obj);
        free(ctx);
        return 0;
    }
    return (jlong)(intptr_t)ctx;
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeInit(
        JNIEnv *env, jobject thiz, jlong handle) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv) return;
    int err = mpv_initialize(ctx->mpv);
    if (err < 0) {
        jclass ex = (*env)->FindClass(env, "java/lang/IllegalStateException");
        if (ex) {
            (*env)->ThrowNew(env, ex, mpv_error_string(err));
        }
        return;
    }
    mpv_request_log_messages(ctx->mpv, "info");
    if (pthread_create(&ctx->event_thread, NULL, event_thread_fn, ctx) == 0) {
        ctx->thread_started = 1;
    }
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeDestroy(
        JNIEnv *env, jobject thiz, jlong handle) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx) return;
    if (ctx->mpv) {
        if (ctx->thread_started) {
            const char *cmd[] = {"quit", NULL};
            mpv_command(ctx->mpv, cmd);
            pthread_join(ctx->event_thread, NULL);
            ctx->thread_started = 0;
        }
        mpv_terminate_destroy(ctx->mpv);
        ctx->mpv = NULL;
    }
    if (ctx->surface_ref) {
        (*env)->DeleteGlobalRef(env, ctx->surface_ref);
        ctx->surface_ref = NULL;
    }
    if (ctx->app_ctx) {
        av_jni_set_android_app_ctx(NULL, NULL);
        (*env)->DeleteGlobalRef(env, ctx->app_ctx);
        ctx->app_ctx = NULL;
    }
    if (ctx->java_obj) {
        (*env)->DeleteGlobalRef(env, ctx->java_obj);
        ctx->java_obj = NULL;
    }
    free(ctx);
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeAttachSurface(
        JNIEnv *env, jobject thiz, jlong handle, jobject surface) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !surface) return;
    jobject new_ref = (*env)->NewGlobalRef(env, surface);
    jobject old_ref = ctx->surface_ref;
    ctx->surface_ref = new_ref;
    int64_t wid = (int64_t)(intptr_t)new_ref;
    mpv_set_property(ctx->mpv, "wid", MPV_FORMAT_INT64, &wid);
    if (old_ref) {
        (*env)->DeleteGlobalRef(env, old_ref);
    }
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeDetachSurface(
        JNIEnv *env, jobject thiz, jlong handle) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx) return;
    if (ctx->mpv) {
        int64_t wid = 0;
        mpv_set_property(ctx->mpv, "wid", MPV_FORMAT_INT64, &wid);
    }
    if (ctx->surface_ref) {
        (*env)->DeleteGlobalRef(env, ctx->surface_ref);
        ctx->surface_ref = NULL;
    }
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeCommand(
        JNIEnv *env, jobject thiz, jlong handle, jobjectArray jcmd) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jcmd) return;
    jsize len = (*env)->GetArrayLength(env, jcmd);
    if (len <= 0) return;
    const char **argv = (const char **)calloc((size_t)len + 1, sizeof(char *));
    jstring *jstrs = (jstring *)calloc((size_t)len, sizeof(jstring));
    if (!argv || !jstrs) {
        free(argv);
        free(jstrs);
        return;
    }
    for (jsize i = 0; i < len; i++) {
        jstrs[i] = (jstring)(*env)->GetObjectArrayElement(env, jcmd, i);
        argv[i] = jstrs[i] ? (*env)->GetStringUTFChars(env, jstrs[i], NULL) : "";
    }
    mpv_command(ctx->mpv, argv);
    for (jsize i = 0; i < len; i++) {
        if (jstrs[i]) {
            if (argv[i]) (*env)->ReleaseStringUTFChars(env, jstrs[i], argv[i]);
            (*env)->DeleteLocalRef(env, jstrs[i]);
        }
    }
    free(argv);
    free(jstrs);
}

JNIEXPORT jint JNICALL Java_dev_jdtech_mpv_MPVLib_nativeSetOptionString(
        JNIEnv *env, jobject thiz, jlong handle, jstring jname, jstring jvalue) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jname || !jvalue) return -1;
    const char *name = (*env)->GetStringUTFChars(env, jname, NULL);
    const char *value = (*env)->GetStringUTFChars(env, jvalue, NULL);
    int res = (name && value) ? mpv_set_option_string(ctx->mpv, name, value) : -1;
    if (name) (*env)->ReleaseStringUTFChars(env, jname, name);
    if (value) (*env)->ReleaseStringUTFChars(env, jvalue, value);
    return (jint)res;
}

JNIEXPORT jobject JNICALL Java_dev_jdtech_mpv_MPVLib_nativeGetPropertyInt(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return NULL;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    int64_t val = 0;
    int err = prop ? mpv_get_property(ctx->mpv, prop, MPV_FORMAT_INT64, &val) : -1;
    if (prop) (*env)->ReleaseStringUTFChars(env, jprop, prop);
    if (err < 0) return NULL;
    return (*env)->NewObject(env, g_cls_integer, g_mid_integer_init, (jint)val);
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeSetPropertyInt(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop, jint value) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    if (prop) {
        int64_t v = (int64_t)value;
        mpv_set_property(ctx->mpv, prop, MPV_FORMAT_INT64, &v);
        (*env)->ReleaseStringUTFChars(env, jprop, prop);
    }
}

JNIEXPORT jobject JNICALL Java_dev_jdtech_mpv_MPVLib_nativeGetPropertyDouble(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return NULL;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    double val = 0.0;
    int err = prop ? mpv_get_property(ctx->mpv, prop, MPV_FORMAT_DOUBLE, &val) : -1;
    if (prop) (*env)->ReleaseStringUTFChars(env, jprop, prop);
    if (err < 0) return NULL;
    return (*env)->NewObject(env, g_cls_double, g_mid_double_init, (jdouble)val);
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeSetPropertyDouble(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop, jdouble value) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    if (prop) {
        double v = (double)value;
        mpv_set_property(ctx->mpv, prop, MPV_FORMAT_DOUBLE, &v);
        (*env)->ReleaseStringUTFChars(env, jprop, prop);
    }
}

JNIEXPORT jobject JNICALL Java_dev_jdtech_mpv_MPVLib_nativeGetPropertyBoolean(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return NULL;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    int val = 0;
    int err = prop ? mpv_get_property(ctx->mpv, prop, MPV_FORMAT_FLAG, &val) : -1;
    if (prop) (*env)->ReleaseStringUTFChars(env, jprop, prop);
    if (err < 0) return NULL;
    return (*env)->NewObject(env, g_cls_boolean, g_mid_boolean_init, val ? JNI_TRUE : JNI_FALSE);
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeSetPropertyBoolean(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop, jboolean value) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    if (prop) {
        int v = value ? 1 : 0;
        mpv_set_property(ctx->mpv, prop, MPV_FORMAT_FLAG, &v);
        (*env)->ReleaseStringUTFChars(env, jprop, prop);
    }
}

JNIEXPORT jstring JNICALL Java_dev_jdtech_mpv_MPVLib_nativeGetPropertyString(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return NULL;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    char *val = prop ? mpv_get_property_string(ctx->mpv, prop) : NULL;
    if (prop) (*env)->ReleaseStringUTFChars(env, jprop, prop);
    if (!val) return NULL;
    jstring jval = (*env)->NewStringUTF(env, val);
    mpv_free(val);
    return jval;
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeSetPropertyString(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop, jstring jvalue) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop || !jvalue) return;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    const char *value = (*env)->GetStringUTFChars(env, jvalue, NULL);
    if (prop && value) {
        mpv_set_property_string(ctx->mpv, prop, value);
    }
    if (prop) (*env)->ReleaseStringUTFChars(env, jprop, prop);
    if (value) (*env)->ReleaseStringUTFChars(env, jvalue, value);
}

JNIEXPORT void JNICALL Java_dev_jdtech_mpv_MPVLib_nativeObserveProperty(
        JNIEnv *env, jobject thiz, jlong handle, jstring jprop, jint format) {
    (void)thiz;
    MpvCtx *ctx = (MpvCtx *)(intptr_t)handle;
    if (!ctx || !ctx->mpv || !jprop) return;
    const char *prop = (*env)->GetStringUTFChars(env, jprop, NULL);
    if (prop) {
        mpv_observe_property(ctx->mpv, 0, prop, (mpv_format)format);
        (*env)->ReleaseStringUTFChars(env, jprop, prop);
    }
}
"""
    )
    run(
        f"{cc} -shared -fPIC -O2 --sysroot={sysroot} "
        f"-I{prefix}/include -I{mpv_dir}/libmpv "
        f"-Wl,-z,max-page-size=16384 -Wl,-rpath,\\$ORIGIN "
        f"{player_c} -L{mpv_build} -L{prefix}/lib -lmpv -lavcodec -llog -lm -pthread "
        f"-o {mpv_build}/libplayer.so"
    )

    # 5. Collect LGPL arm64-v8a jniLibs (FFmpeg 7.1 .so + libffmpeg_exec.so + libmpv.so + libplayer.so)
    arm64_out = OUT_DIR / "arm64-v8a"
    arm64_out.mkdir(parents=True, exist_ok=True)
    # Remove any stale GPL-only libpostproc.so if reusing an older OUT_DIR
    (arm64_out / "libpostproc.so").unlink(missing_ok=True)
    for lib_name in (
        "libavcodec.so",
        "libavdevice.so",
        "libavfilter.so",
        "libavformat.so",
        "libavutil.so",
        "libswresample.so",
        "libswscale.so",
        "libffmpeg_inproc.so",
    ):
        run(f"cp {prefix}/lib/{lib_name} {arm64_out}/")
    run(f"cp {prefix}/bin/ffmpeg {arm64_out}/libffmpeg_exec.so")
    run(f"cp {mpv_build}/libmpv.so {arm64_out}/libmpv.so")
    run(f"cp {mpv_build}/libplayer.so {arm64_out}/libplayer.so")
    run(f"{strip} {arm64_out}/*.so")

    # Verify every FFmpeg/mpv binary has valid $ORIGIN RUNPATH (never broken [RIGIN]).
    for so_file in sorted(arm64_out.glob("*.so")):
        dyn_out = subprocess.check_output(
            [readelf, "-d", str(so_file)], text=True
        )
        runpath_lines = [ln for ln in dyn_out.splitlines() if "RUNPATH" in ln or "RPATH" in ln]
        if any("RIGIN" in ln and "$ORIGIN" not in ln for ln in runpath_lines):
            raise RuntimeError(f"Broken RIGIN runpath in {so_file.name}: {runpath_lines}")
        if not any("$ORIGIN" in ln for ln in runpath_lines):
            raise RuntimeError(f"Missing $ORIGIN runpath in {so_file.name}: {runpath_lines}")

    zip_path = WORK / "daovert-native-libs.zip"
    run(f"cd {OUT_DIR} && zip -r {zip_path} .")
    print(f"DONE! LGPL-2.1+ output at {zip_path}", flush=True)


if __name__ == "__main__":
    main()
