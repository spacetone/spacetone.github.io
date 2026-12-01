#include <jni.h>
#include <dlfcn.h>
#include <stdlib.h>
#include <string.h>
#include <android/log.h>

#define LOG_TAG "DaovertFfmpegJni"

typedef int (*av_jni_set_java_vm_fn)(void *vm, void *log_ctx);
typedef int (*ffmpeg_main_fn)(int argc, char **argv);

static int g_vm_registered = 0;
static ffmpeg_main_fn g_ffmpeg_main = NULL;

JNIEXPORT jint JNICALL JNI_OnLoad(JavaVM *vm, void *reserved) {
    (void)reserved;
    void *avcodec_handle = dlopen("libavcodec.so", RTLD_NOW | RTLD_GLOBAL);
    if (avcodec_handle != NULL) {
        av_jni_set_java_vm_fn set_vm =
            (av_jni_set_java_vm_fn)dlsym(avcodec_handle, "av_jni_set_java_vm");
        if (set_vm != NULL) {
            int rc = set_vm((void *)vm, NULL);
            g_vm_registered = (rc == 0) ? 1 : 0;
            __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                                "av_jni_set_java_vm rc=%d", rc);
        }
    }
    void *inproc_handle = dlopen("libffmpeg_inproc.so", RTLD_NOW | RTLD_GLOBAL);
    if (inproc_handle != NULL) {
        g_ffmpeg_main = (ffmpeg_main_fn)dlsym(inproc_handle, "ffmpeg_main");
        __android_log_print(ANDROID_LOG_INFO, LOG_TAG,
                            "libffmpeg_inproc loaded, ffmpeg_main=%p", (void *)g_ffmpeg_main);
    }
    return JNI_VERSION_1_6;
}

JNIEXPORT jboolean JNICALL
Java_dev_spacetone_daovert_engine_ffmpeg_FfmpegJniBridge_nativeIsVmRegistered(
    JNIEnv *env, jobject thiz) {
    (void)env;
    (void)thiz;
    return (g_vm_registered && g_ffmpeg_main != NULL) ? JNI_TRUE : JNI_FALSE;
}

JNIEXPORT jint JNICALL
Java_dev_spacetone_daovert_engine_ffmpeg_FfmpegJniBridge_nativeExecuteFfmpeg(
    JNIEnv *env, jobject thiz, jobjectArray args) {
    (void)thiz;
    if (g_ffmpeg_main == NULL || args == NULL) {
        return -1;
    }
    jsize len = (*env)->GetArrayLength(env, args);
    if (len < 0) {
        return -1;
    }
    int argc = (int)len + 1;
    char **argv = (char **)calloc((size_t)argc + 1, sizeof(char *));
    if (argv == NULL) {
        return -1;
    }
    argv[0] = (char *)"ffmpeg";
    for (jsize i = 0; i < len; i++) {
        jstring jstr = (jstring)(*env)->GetObjectArrayElement(env, args, i);
        if ((*env)->ExceptionCheck(env)) {
            (*env)->ExceptionClear(env);
            for (jsize j = 0; j < i; j++) {
                free(argv[j + 1]);
            }
            free(argv);
            return -1;
        }
        if (jstr == NULL) {
            argv[i + 1] = strdup("");
            if (argv[i + 1] == NULL) {
                for (jsize j = 0; j < i; j++) {
                    free(argv[j + 1]);
                }
                free(argv);
                return -1;
            }
            continue;
        }
        const char *utf = (*env)->GetStringUTFChars(env, jstr, NULL);
        if ((*env)->ExceptionCheck(env) || utf == NULL) {
            if ((*env)->ExceptionCheck(env)) {
                (*env)->ExceptionClear(env);
            }
            if (utf != NULL) {
                (*env)->ReleaseStringUTFChars(env, jstr, utf);
            }
            (*env)->DeleteLocalRef(env, jstr);
            for (jsize j = 0; j < i; j++) {
                free(argv[j + 1]);
            }
            free(argv);
            return -1;
        }
        argv[i + 1] = strdup(utf);
        (*env)->ReleaseStringUTFChars(env, jstr, utf);
        (*env)->DeleteLocalRef(env, jstr);
        if (argv[i + 1] == NULL) {
            for (jsize j = 0; j < i; j++) {
                free(argv[j + 1]);
            }
            free(argv);
            return -1;
        }
    }
    int rc = g_ffmpeg_main(argc, argv);
    for (int i = 1; i < argc; i++) {
        free(argv[i]);
    }
    free(argv);
    return (jint)rc;
}
