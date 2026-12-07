"""Source-mode launcher; dispatch multiprocessing before loading the Qt UI."""
import multiprocessing

if __name__ == '__main__':
    multiprocessing.freeze_support()
    from portable_entry import main
    main()
