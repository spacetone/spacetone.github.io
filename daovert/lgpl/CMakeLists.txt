cmake_minimum_required(VERSION 3.22.1)
project("daovert_ffmpeg_jni" LANGUAGES C)

add_library(daovert_ffmpeg_jni SHARED ffmpeg_jni.c)

target_link_options(daovert_ffmpeg_jni PRIVATE "-Wl,-z,max-page-size=16384")
target_link_libraries(daovert_ffmpeg_jni log dl)
