from kafka import KafkaProducer

producer = KafkaProducer(bootstrap_servers="localhost:9092")
print("Connected OK to Kafka!")
producer.close()