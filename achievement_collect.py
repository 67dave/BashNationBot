"""Core job: find new achievements and save them in achievement_registry. The Discord bot only reads them."""
import achievement_tracker

if __name__ == '__main__':
    found = achievement_tracker.collect()
    if found['added']:
        print(achievement_tracker.now()[:19], found['added'], 'new achievements')
