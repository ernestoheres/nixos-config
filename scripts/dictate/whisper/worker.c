/* One context per F2 hold. stdin: uint32 sample count + signed PCM16 at 16 kHz.
 * stdout: one UTF-8 line per window. No transcript or audio on disk. */
#include <ggml-backend.h>
#include <whisper.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define LIMIT (16 * WHISPER_SAMPLE_RATE)
static int16_t pcm[LIMIT];
static float samples[LIMIT];

int main(int argc, char **argv) {
    if (argc != 3 && argc != 4) return 2;
    ggml_backend_load_all_from_path(argv[2]);
    struct whisper_context_params init = whisper_context_default_params();
    init.flash_attn = true;
    struct whisper_context *ctx = whisper_init_from_file_with_params(argv[1], init);
    if (!ctx) return 1;

    struct whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.n_threads = 6;
    p.greedy.best_of = 1;
    p.language = "auto";
    p.no_context = true;
    p.no_timestamps = true;
    p.single_segment = true;
    p.suppress_nst = true;
    p.temperature_inc = 0;
    p.print_progress = p.print_realtime = p.print_timestamps = false;
    /* Only the benchmark passes a prompt; normal F2 remains unprompted. */
    p.initial_prompt = argc == 4 ? argv[3] : NULL;
    uint32_t n;
    while (fread(&n, sizeof(n), 1, stdin) == 1) {
        if (!n || n > LIMIT || fread(pcm, sizeof(*pcm), n, stdin) != n) return 2;
        uint32_t voiced = 0;
        for (uint32_t i = 0; i < n; ++i) {
            samples[i] = pcm[i] / 32768.f;
            if (pcm[i] >= 450 || pcm[i] <= -450) ++voiced;
        }
        if (voiced < 80) {
            puts("");
            fflush(stdout);
            continue;
        }
        if (whisper_full(ctx, p, samples, n)) return 1;
        for (int i = 0; i < whisper_full_n_segments(ctx); ++i) {
            if (whisper_full_get_segment_no_speech_prob(ctx, i) > 0.65f) continue;
            const char *s = whisper_full_get_segment_text(ctx, i);
            for (; *s; ++s) putchar(*s == '\r' || *s == '\n' ? ' ' : *s);
        }
        putchar('\n');
        fflush(stdout);
    }
    whisper_free(ctx);
    return 0;
}
