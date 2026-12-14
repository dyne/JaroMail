/*
 * C version by Wessel Dankers <wsl@fruit.eu.org>
 *
 * This code is in the public domain.
 *
 */
#ifdef HAVE_CONFIG_H
#include "config.h"
#endif

#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <string.h>
#include <errno.h>
#include <sys/wait.h>

void print_usage(const char *progname) {
	fprintf(stderr, "Usage: %s [--show-command-on-error] command [args] [-- prefix values]\n", progname);
	exit(1);
}

static int run_command(char **opts) {
	pid_t child, waited;
	int status;

	child = fork();
	if (child < 0) {
		perror("gpgewrap: fork");
		return 2;
	}
	if (child == 0) {
		execvp(opts[0], opts);
		perror(opts[0]);
		_exit(2);
	}

	do {
		waited = waitpid(child, &status, 0);
	} while (waited < 0 && errno == EINTR);
	if (waited < 0) {
		perror("gpgewrap: waitpid");
		return 2;
	}

	status = WIFEXITED(status) ? WEXITSTATUS(status) : 128 + WTERMSIG(status);
	if (status != 0) {
		fprintf(stderr, "gpgewrap: command failed (status %d):", status);
		for (char **arg = opts; *arg; arg++) {
			fputs(" '", stderr);
			for (const unsigned char *p = (const unsigned char *)*arg; *p; p++) {
				if (*p == '\'')
					fputs("'\\''", stderr);
				else if (*p < ' ' || *p == 127)
					fprintf(stderr, "\\x%02x", (unsigned int)*p);
				else
					fputc(*p, stderr);
			}
			fputc('\'', stderr);
		}
		fputc('\n', stderr);
	}
	return status;
}

int main(int argc, char **argv) {
	char **opts, **opt, *pfx;
	int i, status, first = 1;

	if (argc > 1 && !strcmp(argv[1], "--show-command-on-error"))
		first++;
	if (argc <= first)
		print_usage(argv[0]);

	opts = malloc((2 * argc + 1) * sizeof (* opts));	/* __MEM_CHECKED__ */
	if(!opts) {
		perror(argv[0]);
		exit(2);
	}

	opt = opts;
	*opt++ = argv[first];
	pfx = NULL;

	for(i = first + 1; i < argc; ) {
		if(!strcmp(argv[i], "--")) {
			i += 2;
			if(i > argc) {
				print_usage(argv[0]);
			}
			pfx = argv[i-1];
		}
		if(pfx)
			*opt++ = pfx;
		*opt++ = argv[i++];
	}
	*opt = NULL;

	if (first > 1) {
		status = run_command(opts);
	} else {
		execvp(opts[0], opts);
		perror(argv[0]);
		status = 2;
	}
	free(opts);
	return status;
}
