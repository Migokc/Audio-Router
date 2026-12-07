"""Frozen entry point; multiprocessing must dispatch before importing the GUI."""
import multiprocessing
import os
import sys

if __name__ == '__main__':
    if sys.stdout is None:
        sys.stdout = open(os.devnull, 'w')
    if sys.stderr is None:
        sys.stderr = open(os.devnull, 'w')
    multiprocessing.freeze_support()
    from early_feedback import feedback
    feedback.update('Loading interface...')
    from portable_entry import main
    main()
