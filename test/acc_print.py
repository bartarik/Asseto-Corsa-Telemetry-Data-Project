from datetime import datetime
import time

from pyaccsharedmemory import accSharedMemory

def main():
    asm = accSharedMemory()

    try:
        while True:
            sm = asm.read_shared_memory()

            if sm is not None:
                phys = sm.Physics
                gra  = sm.Graphics
                sta  = sm.Static

                print("-" * 60)
                print("Time:        ", datetime.now().isoformat())
                print("Car model:   ", sta.car_model)
                print("Track:       ", sta.track)
                print("Player:      ", sta.player_name)
                print("Session:     ", gra.session_type, "| Status:", gra.status)

                print("Lap/Pos:     ", gra.completed_lap, "/", gra.position)
                print("Current lap: ", gra.current_time, "ms")
                print("Best lap:    ", gra.best_time, "ms")

                print("Speed:       ", phys.speed_kmh, "km/h")
                print("RPM:         ", phys.rpm)
                print("Gear:        ", phys.gear)
                print("Fuel:        ", phys.fuel, "L")

                print("Number of session: ", sta.number_of_session)
                print("Session type: ", gra.session_type)
                print("Session index:", gra.session_index)

                print("Is valid lap: ", gra.is_valid_lap)
                print("Distance traveled: ", gra.distance_traveled, "m")

                print("Car id:      ", gra.car_id)
                print("Max rpm:       ", sta.max_rpm)
                print("Player car id: ", gra.player_car_id)
                print("Car coordinates:  ", gra.normalized_car_position) 
                print("Car world coordinates:  ", gra.car_coordinates)

            time.sleep(0.2)

    except KeyboardInterrupt:
        print("Stopping...")

    finally:
        asm.close()

if __name__ == "__main__":
    main()
