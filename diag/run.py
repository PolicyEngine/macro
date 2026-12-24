# The model process re-imports the main module, so srv must sit behind this guard.
if __name__ == "__main__":
    import sys; sys.path.insert(0, "/diag")
    import srv
