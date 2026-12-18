"""从根项目启动拾言，先分流打包后的子进程。"""

if __name__ == "__main__":
    from multiprocessing import freeze_support

    freeze_support()
    from wordkeep.qt.bootstrap import main

    raise SystemExit(main())
