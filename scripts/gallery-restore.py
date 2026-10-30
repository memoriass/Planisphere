"""Local restore command; the target DB URL is supplied only through the environment."""
from app.maintenance.restore import main


if __name__ == '__main__':
    main()
